using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using System.Security.Cryptography;
using System.Text;
using Microsoft.Win32;
using File=LongFile;
using Directory=LongDirectory;

class RemovalPlan {public string root,data_root,version,hash;public string[] program_files,program_dirs,legacy_empty_versions;public bool sandbox;}
static class Lifecycle {
    static string Canon(string p){return Path.GetFullPath(p).TrimEnd('\\');}
    static bool Equal(string a,string b){return String.Equals(Canon(a),Canon(b),StringComparison.OrdinalIgnoreCase);}
    static void Owner(string root,string marker){Engine.NoReparse(root);var o=Engine.Load<Dictionary<string,object>>(Path.Combine(root,marker));if(!o.ContainsKey("owner")||Convert.ToString(o["owner"])!=Engine.Owner)throw new Exception("OWNER_CONFLICT");}
    public static void Walk(string root,List<string> files,List<string> dirs){Engine.NoReparse(root);foreach(string path in Directory.EnumerateFileSystemEntries(root)){Engine.NoReparse(path);if(Directory.Exists(path)){Walk(path,files,dirs);dirs.Add(path);}else files.Add(path);}}
    public static RemovalPlan Plan(string root,bool sandbox,Action<int,string,bool> progress){
        root=Engine.RootPath(root);if(sandbox)Engine.Sandbox(root);Owner(root,"install-owner.json");State s=Engine.ReadState(root);if(s.sandbox_only!=sandbox)throw new Exception("UNINSTALL_SCOPE_MISMATCH");Engine.CheckRunning(root);
        // The data stays, so it need not be there: its drive may not be connected.
        if(Directory.Exists(s.data_root))Engine.CheckRoots(root,s.data_root);
        var files=new List<string>();var manifests=new List<string>();var dirs=new List<string>();var legacy=new List<string>();var managers=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        string versions=Path.Combine(root,"versions");Engine.NoReparse(versions);
        foreach(string version in Directory.GetDirectories(versions)){
            Engine.NoReparse(version);var actual=new List<string>();var tree=new List<string>();Walk(version,actual,tree);
            string mf=Path.Combine(version,"manifest.json");
            if(!File.Exists(mf)){
                // Legacy empty trees require both the old uninstall receipt and exact version receipt.
                string oldRemoval=Path.Combine(root,"uninstall-receipt.json"), oldInstall=Path.Combine(root,"receipts",Path.GetFileName(version)+".json");
                if(actual.Count!=0||!File.Exists(oldRemoval)||!File.Exists(oldInstall))throw new Exception("FAILED_STAGING_REQUIRES_REVIEW");
                var ur=Engine.Load<Dictionary<string,object>>(oldRemoval);var ir=Engine.Load<Dictionary<string,object>>(oldInstall);
                if(!ur.ContainsKey("status")||Convert.ToString(ur["status"])!="PROGRAM_REMOVED_DATA_RETAINED"||!ur.ContainsKey("data_root")||!Equal(Convert.ToString(ur["data_root"]),s.data_root)||!ir.ContainsKey("version")||!Equal(Convert.ToString(ir["version"]),version)||!ir.ContainsKey("status")||Convert.ToString(ir["status"])!="PASS")throw new Exception("EMPTY_VERSION_OWNERSHIP_UNVERIFIED");
                legacy.Add(version);dirs.AddRange(tree);dirs.Add(version);continue;
            }
            Manifest m=Engine.Load<Manifest>(mf);if(m.schema!=1||m.label!="TEST_ONLY_UNSIGNED"||m.members==null||m.contract!=s.contract)throw new Exception("UNINSTALL_MANIFEST_INVALID");
            var allowed=new HashSet<string>(StringComparer.OrdinalIgnoreCase){mf,Path.Combine(version,"version-state.json")};
            foreach(var member in m.members){if(!member.path.StartsWith("app/")&&member.path!="prerequisites/WebView2-X64.exe")throw new Exception("UNINSTALL_MEMBER_ROLE_INVALID");allowed.Add(Engine.Under(version,member.path));}
            if(actual.Any(p=>!allowed.Contains(p)))throw new Exception("UNKNOWN_PROGRAM_FILE_REQUIRES_REVIEW");
            files.AddRange(actual.Where(p=>!Equal(p,mf)));manifests.Add(mf);dirs.AddRange(tree);dirs.Add(version);
            if(m.engine_sha256!=null&&m.engine_sha256.Length==64){foreach(string prefix in new[]{"manager-","Memorive.Manager-"}){string manager=Path.Combine(root,prefix+m.engine_sha256.Substring(0,12)+".exe");if(File.Exists(manager)&&Engine.Hash(manager)==m.engine_sha256)managers.Add(manager);}}
            progress(6+Math.Min(8,files.Count/300),"正在核对程序文件清单",false);
        }
        files.AddRange(managers.Where(p=>!Equal(p,Engine.Self)));
        string stable=Path.Combine(root,"Memorive.exe");
        if(File.Exists(stable)){
            var active=Engine.Load<Manifest>(Path.Combine(s.version,"manifest.json"));var entry=active.members.SingleOrDefault(x=>x.path=="app/_internal/update/Memorive.Launcher.exe");
            if(entry==null||!String.Equals(Engine.Hash(stable),entry.sha256,StringComparison.OrdinalIgnoreCase))throw new UpdateError("UPDATE_STABLE_ENTRY_OWNERSHIP_INVALID");
            files.Add(stable);
        }
        // The manifests are removed last: an uninstall that stopped knows what is left by them when it is tried again.
        files.AddRange(manifests);
        var plan=new RemovalPlan{root=root,data_root=s.data_root,version=s.version,sandbox=sandbox,program_files=files.Distinct(StringComparer.OrdinalIgnoreCase).ToArray(),program_dirs=dirs.OrderByDescending(p=>p.Length).ToArray(),legacy_empty_versions=legacy.ToArray()};
        plan.hash=HashPlan(plan);return plan;
    }
    static string HashPlan(RemovalPlan p){using(var sha=SHA256.Create())return BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(Engine.Json.Serialize(new{p.root,p.data_root,p.version,p.program_files,p.program_dirs,p.legacy_empty_versions,p.sandbox})))).Replace("-","");}
    public static void Remove(string root,bool sandbox,string confirmedHash,Action<int,string,bool> progress,Func<bool> cancel){
        using(var l=new FileStream(LongFile.N(Path.Combine(Engine.RootPath(root),"transaction.lock")),FileMode.Open,FileAccess.ReadWrite,FileShare.None)){
            var p=Plan(root,sandbox,progress);if(confirmedHash!=null&&p.hash!=confirmedHash)throw new Exception("REMOVAL_PLAN_CHANGED_CONFIRM_AGAIN");
            // No deletion precedes this cancellation and inventory boundary.
            if(cancel())throw new OperationCanceledException("卸载已取消，程序和个人数据均未更改。");
            var locks=new List<FileStream>();
            try{
                // A program that runs cannot be deleted; it cannot be opened for writing either.
                foreach(string file in p.program_files){Engine.NoReparse(file);locks.Add(new FileStream(LongFile.N(file),FileMode.Open,FileAccess.ReadWrite,FileShare.None));}
                if(!sandbox)using(var key=Registry.CurrentUser.OpenSubKey(Engine.RegPath)){if(key!=null&&!Equal(Convert.ToString(key.GetValue("InstallLocation")),p.root))throw new Exception("UNINSTALL_REGISTRY_OWNER_MISMATCH");}
                if(cancel())throw new OperationCanceledException("卸载已取消，程序和个人数据均未更改。");
            }finally{foreach(var f in locks)f.Dispose();}
            progress(20,"正在移除程序文件",true);
            int count=0;foreach(string f in p.program_files){Engine.NoReparse(f);File.Delete(f);count++;if(count%60==0)progress(20+count*50/p.program_files.Length,"正在移除程序文件",true);}
            // A folder that is open somewhere, as in a terminal, is left empty.
            foreach(string d in p.program_dirs){Engine.NoReparse(d);if(Directory.Exists(d)&&!Directory.EnumerateFileSystemEntries(d).Any())try{Directory.Delete(d);}catch(IOException){}}
            if(!sandbox)RemoveRegistration(p.root);
            string receipt=Path.Combine(p.root,"receipts","uninstall-"+Guid.NewGuid().ToString("N")+".json");
            Engine.Save(receipt,new{status="PROGRAM_REMOVED_DATA_RETAINED",data_root=p.data_root,plan_hash=p.hash,program_removed=true,data_removed=false,created=DateTime.UtcNow.ToString("o")});
            var result=new{status="PROGRAM_REMOVED_DATA_RETAINED",data_root=p.data_root,plan_hash=p.hash,program_removed=true,data_removed=false,evidence_retained=true,legacy_empty_versions=p.legacy_empty_versions,created=DateTime.UtcNow.ToString("o")};
            File.Delete(Path.Combine(p.root,"current.json"));
            Engine.Save(Path.Combine(p.root,"uninstall-receipt.json"),result);Engine.Save(receipt+".completed.json",result);progress(100,"卸载完成",true);
        }
    }
    static void RemoveRegistration(string root){Engine.RemoveLegacyShortcuts(root);State s=Engine.ReadState(root);Registry.CurrentUser.DeleteSubKeyTree(Engine.RegPath,false);string menu=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs),"Memorive");foreach(string name in new[]{"Memorive.lnk","维护 Memorive.lnk"}){string p=Path.Combine(menu,name);if(File.Exists(p))File.Delete(p);}if(Directory.Exists(menu)&&!Directory.EnumerateFileSystemEntries(menu).Any())Directory.Delete(menu);string desktop=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),"Memorive.lnk");if(s.desktop_shortcut&&File.Exists(desktop))File.Delete(desktop);}
}
