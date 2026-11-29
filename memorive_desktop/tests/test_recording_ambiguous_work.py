"""Observe the complete recorder state and how many candidate message lists it constructs."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest


@pytest.mark.parametrize("scenario", ["repeated", "unique", "same_position", "gaps", "ids", "empty", "limit"])
def test_ambiguous_recording_observations(tmp_path, record_property, scenario):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is not installed")
    source = Path(__file__).resolve().parents[1] / "source/memorive/sessions/companion/extension/recording.js"
    script = tmp_path / "measure.cjs"
    script.write_text(r"""
const fs = require("fs"), vm = require("vm");
const [file, scenario] = process.argv.slice(2);
const entry = 'const combine = (record, window, offset) => {';
const original = fs.readFileSync(file, "utf8");
if (original.split(entry).length !== 2) throw Error("recorder combine entry unavailable");
const context = {calls:0};
vm.runInNewContext(original.replace(entry, entry + "globalThis.calls++;"), context);
const {createMerger,createRecorder} = context.MEMORIVE_SCROLL_RECORDING;
const row = (role,text,extra={}) => ({role,text,...extra});
const q=row("user","Question"), a=row("assistant","Answer");
const repeated = Array.from({length:160}, () => row("assistant","OK"));
const windows = {
  repeated: [repeated, repeated.slice(0,2)],
  unique: [[q,a], [a,row("user","Another question")]],
  same_position: [[q,a,q,a], [q,a]],
  gaps: [[q,a],[row("assistant","Different")],[a,row("assistant","Different")]],
  ids: [[row("user","Q",{source_key:"one"}),row("assistant","A",{source_order:2})],
        [row("assistant","A revised",{source_order:2}),row("user","Q2",{source_order:3})]],
  empty: [[], [row("user","")]],
  limit: [[q,a],[row("user","Other"),row("assistant","Other")]]
}[scenario];
(async () => {
  const merger=createMerger(scenario==="limit"?{maxRows:2}:{});
  const steps=[];
  for(const w of windows){
    try {steps.push([merger.add(w),merger.result(),merger.fragmentCount()]);}
    catch(e){steps.push([e.name,e.message,merger.result(),merger.fragmentCount()]);}
  }
  const candidates=context.calls;
  let next=0, canceled=0, saved=[];
  const recorder=createRecorder({
    capture:()=>({source_url:"synthetic",messages:windows[next]}),
    validate:()=>{},now:()=>50,schedule:()=>7,cancel:()=>{canceled++;},
    finish:async(conversation,token)=>{saved.push({conversation,token});return {ok:true};}
  });
  const start=recorder.start({token:"t",deadline:10000});
  for(next=1;next<windows.length;next++) recorder.sample(true);
  const final=await recorder.stop();
  console.log(JSON.stringify({observation:{steps,start,final,saved,canceled},candidates}));
})().catch(e=>{console.error(e);process.exitCode=1;});
""", encoding="utf8")
    result = subprocess.run([node, str(script), str(source), scenario], capture_output=True, text=True,
                            encoding="utf8", check=True, timeout=10)
    measured = json.loads(result.stdout)
    observation = measured["observation"]
    assert observation["canceled"] == 1
    if scenario == "repeated":
        assert observation["steps"][-1][0] == "AMBIGUOUS" and len(observation["steps"][-1][1]["messages"]) == 160
    if scenario == "unique":
        assert observation["final"]["status"] == "SAVED" and len(observation["saved"]) == 1
    if scenario == "limit":
        assert observation["steps"][-1][:2] == ["Error", "RECORDING_SIZE_LIMIT"]
    record_property("complete_recording", json.dumps(observation, sort_keys=True, ensure_ascii=False))
    record_property("candidate_lists", measured["candidates"])
