using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;

// A storage location: a folder outside the data that papers are kept in (source/memorive/platform/folders/storage.py).
// An uninstall leaves it alone, as it does the data, and its page names both. HtmlWizard asks.
class StoragePlace {
    public string id,name,path;
    // Those of the register, in its order; one the user took off the list as long as papers are in it. null: the
    // register cannot be read, as when the drive of the data is not connected.
    public static StoragePlace[] Registered(string root,string data){
        try{
            if(!IsFolder(data))return null;
            string register=LongFile.N(Path.Combine(Engine.StateInUse(root),@"profile\core_jobs\storage.sqlite3"));
            if(!File.Exists(register))return new StoragePlace[0];
            return WindowsSqlite.Rows(register,"SELECT id, name, path FROM locations WHERE removed=0 OR id IN (SELECT location FROM products) ORDER BY rowid",3)
                .Select(row=>new StoragePlace{id=row[0],name=row[1],path=row[2]}).ToArray();
        }catch(Exception){return null;}
    }
    // Whether the folder of the location is there: it has a file with the location's id (storage.py, identity).
    public bool There(){
        try{return Convert.ToString(Engine.Json.Deserialize<Dictionary<string,object>>(File.ReadAllText(Long(Path.Combine(path,"memorive-storage.json")),Encoding.UTF8))["id"])==id;}
        catch(Exception){return false;}
    }
    public static bool IsFolder(string path){return Directory.Exists(Long(path));}
    // A location may be on the network.
    static string Long(string path){return path.StartsWith(@"\\")?path:LongFile.N(path);}
}

// The SQLite of Windows, for reading.
static class WindowsSqlite {
    const int OK=0,ROW=100,DONE=101,READONLY=1;
    [DllImport("winsqlite3.dll")] static extern int sqlite3_open_v2(byte[] file,out IntPtr db,int flags,IntPtr vfs);
    [DllImport("winsqlite3.dll")] static extern int sqlite3_busy_timeout(IntPtr db,int milliseconds);
    [DllImport("winsqlite3.dll",CharSet=CharSet.Unicode)] static extern int sqlite3_prepare16_v2(IntPtr db,string sql,int bytes,out IntPtr statement,IntPtr tail);
    [DllImport("winsqlite3.dll")] static extern int sqlite3_step(IntPtr statement);
    [DllImport("winsqlite3.dll")] static extern IntPtr sqlite3_column_text16(IntPtr statement,int column);
    [DllImport("winsqlite3.dll")] static extern int sqlite3_finalize(IntPtr statement);
    [DllImport("winsqlite3.dll")] static extern int sqlite3_close(IntPtr db);
    public static List<string[]> Rows(string file,string sql,int columns){
        var rows=new List<string[]>();IntPtr db,statement=IntPtr.Zero;
        int code=sqlite3_open_v2(Encoding.UTF8.GetBytes(file+"\0"),out db,READONLY,IntPtr.Zero);
        try{
            if(code==OK)code=sqlite3_busy_timeout(db,2000);
            if(code==OK)code=sqlite3_prepare16_v2(db,sql,-1,out statement,IntPtr.Zero);
            if(code==OK)while((code=sqlite3_step(statement))==ROW)
                rows.Add(Enumerable.Range(0,columns).Select(i=>Marshal.PtrToStringUni(sqlite3_column_text16(statement,i))).ToArray());
            if(code!=DONE)throw new IOException("SQLITE_"+code);
            return rows;
        }finally{sqlite3_finalize(statement);sqlite3_close(db);}
    }
}
