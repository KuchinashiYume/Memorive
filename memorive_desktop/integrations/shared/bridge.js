'use strict';
/* Calls to Memorive as lines to a process of it, which ends by itself soon after the last one (companion.serve). A process answers
   one call after the other: those that can take long (bringing papers in) have a process of their own, and time is counted only
   for the call that is being answered.

   start(heard, ended) begins a process and gives {write(text), kill(), close()}: heard(text) takes what it prints, ended(errors)
   its end. timers: {setTimeout, clearTimeout} of the app. */
const MEMO_LONG = { preview: 30, commit: 120, retry: 120, update: 30, refresh: 30 }; // minutes; two for every other call
var MemoBridge = class {
  constructor(start, timers) { Object.assign(this, { start, timers, number: 0, lanes: {} }); }
  call(method, params) {
    const name = method in MEMO_LONG ? 'long' : 'quick', lane = this.lanes[name] = this.lanes[name] || { open: new Map(), process: null, begun: null };
    return new Promise((resolve, reject) => {
      const id = ++this.number;
      this.send(lane, { id, resolve, reject, minutes: MEMO_LONG[method] || 2, line: JSON.stringify({ id, method: 'connector.' + method, params: params || {} }) + '\n' });
    });
  }
  async send(lane, call) {
    try {
      if (!lane.process) await (lane.begun = lane.begun || this.begin(lane).finally(() => { lane.begun = null; }));
      lane.open.set(call.id, call);
      if (lane.open.size === 1) this.watch(lane);
      lane.process.write(call.line);
    } catch (e) { lane.open.delete(call.id); call.reject(e); }
  }
  async begin(lane) {
    let rest = '';
    const process = {};
    const heard = text => {
      rest += text;
      for (let at; (at = rest.indexOf('\n')) >= 0;) {
        const line = rest.slice(0, at);
        rest = rest.slice(at + 1);
        let answer;
        try { answer = JSON.parse(line); } catch (e) { continue; }
        const call = lane.open.get(answer.id);
        if (!call) continue;
        lane.open.delete(call.id);
        this.watch(lane);
        if (answer.error) call.reject(Error(answer.error)); else call.resolve(answer.result);
      }
    };
    const ended = errors => {
      if (process.over) return;
      process.over = true;
      if (lane.process !== process) return;
      lane.process = null;
      this.timers.clearTimeout(lane.timer);
      const code = (errors.trim().match(/[A-Z][A-Z0-9_]{3,}$/) || [])[0], calls = [...lane.open.values()];
      lane.open.clear();
      // It had ended for want of calls while this one was on its way: asked once more.
      for (const call of calls) if (!errors.trim() && !call.again) { call.again = true; this.send(lane, call); } else call.reject(Error(code || 'PROGRAM_ENDED'));
    };
    Object.assign(process, await this.start(heard, ended));
    if (process.over) throw Error('PROGRAM_ENDED');
    lane.process = process;
  }
  watch(lane) {
    this.timers.clearTimeout(lane.timer);
    const [first] = lane.open.values();
    if (!first) return;
    lane.timer = this.timers.setTimeout(() => {
      const { process } = lane, calls = [...lane.open.values()];
      lane.process = null;
      lane.open.clear();
      process.kill();
      for (const call of calls) call.reject(Error('PROGRAM_TIMEOUT'));
    }, first.minutes * 60000);
  }
  stop() { for (const lane of Object.values(this.lanes)) if (lane.process) { lane.process.close(); lane.process = null; } }
};
if (typeof module !== 'undefined') module.exports = { MemoBridge };
