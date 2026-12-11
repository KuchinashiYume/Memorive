export type MemoMethod = 'memo.capabilities' | 'memo.projects' | 'memo.connections' | 'memo.search' | 'memo.read_evidence' | 'memo.prepare_tension' | 'memo.skill_context' | 'memo.skill_answer' | 'memo.submit_draft' | 'memo.import_preview' | 'memo.import_commit' | 'memo.outputs' | 'memo.export' | 'memo.writeback_prepare' | 'memo.writeback_ack' | 'memo.job_submit' | 'memo.job_status' | 'memo.job_lookup' | 'memo.job_cancel' | 'memo.events' | 'memo.work_list' | 'memo.work_resume' | 'memo.work_update' | 'memo.work_search' | 'memo.work_report' | 'memo.judgment_history' | 'memo.paper_search' | 'memo.card_entries' | 'memo.read_card_entry' | 'memo.read_entry_evidence' | 'memo.check_sentence' | 'memo.card_draft_submit' | 'memo.card_draft_status' | 'memo.paper_notes' | 'memo.search_preferences' | 'memo.search_preferences_preview' | 'memo.search_preferences_apply' | 'memo.search_preferences_undo';
export interface MemoEvent { cursor:number; type:string; id:string; at:string; project:string; kind:string; state:string|null; revision:number; }
export interface MemoEvents { events:MemoEvent[]; next_cursor:number; has_more:boolean; }
export interface MemoJob { id:string; status:'QUEUED'|'RUNNING'|'DISPATCHED'|'COMPLETE'|'ERROR'|'CANCELLED'|'INTERRUPTED'|'UNAVAILABLE'|'PAUSED'|'CANCELLING'; stage?:string; waits_for?:'desktop'|'person'|null; step?:string|null; reason?:string|null;
 next?:{method:MemoMethod;arguments?:Record<string,unknown>;why?:string}[]; result?:Record<string,unknown>; error?:string; }
export interface MemoCall { method:MemoMethod; arguments:Record<string,unknown>; }
export type MemoLayer = 'card'|'analysis'|'original'|'cleaned';
export interface MemoPaper { paper_id:string; source_sha256:string; title:string; card:{card_version_id:string; label:'project_included'; current_state:'available'|'missing'|'offline'|'analysis_only'; completion_status?:string|null}|null; hit_layers:MemoLayer[]; reasons:string[]; excerpts:{evidence_id:string; layer:MemoLayer; text:string; page:number|null; lines:[number,number]; card_version_id?:string; entry_id?:string; field_path?:string}[]; indexed_fields:string[]; gaps:string[]; next:MemoCall[]; private_notes?:number; }
export interface MemoPaperSearch { papers:MemoPaper[]; truncated:boolean; request:{paper_limit:number; excerpts_per_paper:number}; gaps:string[]; }
export type MemoNoteState = 'current'|'edited'|'deleted'|'stale'|'offline'|'revoked';
export interface MemoNote { note_ref:string; kind:'annotation'|'note'; highlight?:string; comment?:string; text?:string; truncated?:boolean; page:number|null; sha256:string; open:string|null; state:MemoNoteState; synced_at:string|null; evidence_ids?:string[]; content_hash?:string; hit?:('highlight'|'comment'|'note'|'title')[]; }
export interface MemoNotePaper { paper_id:string|null; source_sha256:string|null; title:string; in_project_papers:boolean; notes:MemoNote[]; }
export interface MemoNoteAccess { connection_id:string; name:string; state:'granted'|'revoked'; model:boolean; online:boolean; synced_at:string|null; }
export interface MemoPaperNotes { access:MemoNoteAccess[]; papers?:MemoNotePaper[]; note?:MemoNote|{note_ref:string; state:'deleted'|'revoked'; paper?:Omit<MemoNotePaper,'notes'>|null}; next_cursor?:string|null; gaps?:string[]; }
export interface MemoEntryRef { paper_id:string; card_version_id:string; entry_id:string; }
export interface MemoCardEntries { paper_id:string; card_version_id:string; label:'project_included'; current_state:string; entries:{entry_id:string; kind:string; field_path:string; summary:string; credibility:string; needs_review:boolean|null; evidence_count:number}[]; next_cursor:string|null; }
export interface MemoAnchor { anchor_id:string; scope:'entry'|'field'|'card'; quote:string|null; section_page:string|null; }
export interface MemoCardEntry { ref:MemoEntryRef; source_sha256:string; kind:string; field_path:string; raw_value:unknown; status:{needs_review:boolean|null; credibility:string; credibility_note:string|null; danger:string|null}; anchors:MemoAnchor[]; evidence:Record<string,unknown>[]; lineage:Record<string,unknown>|null; gaps:string[]; next:MemoCall[]; }
/** Ranges count Unicode code points of text, end not included; slice a JavaScript string after converting to UTF-16. */
export interface MemoRange { start:number; end:number; role:'quote'|'value_cell'|'row_header'|'column_header'|'table_caption'|'method_qualifier'; }
export interface MemoEntryLocation { source_sha256:string; card_version_id:string; entry_id:string; anchor_id:string; artifact_id:string; content_hash:string; evidence_id:string|null; text:string|null; page:number|null; offset_unit:'unicode_code_point'; ranges:MemoRange[]; status:'quote_found'|'quote_found_condition_pending'|'table_cell_located'|'candidate'|'missing'|'source_unavailable'; missing:string[]; }
export interface MemoEntryEvidence { ref:MemoEntryRef; anchor_id:string; card_quote:string|null; original_read:boolean; locations:MemoEntryLocation[]; read_scope:{materials:string[]}; gaps:string[]; open:MemoCall[]; }
export class MemoClient {
 constructor(command:string[],workspace:string,clientId:string,options?:{timeout?:number});
 /** For memo.submit_draft, reason is an optional string explaining why you are proposing this version. */
 call<T=Record<string,unknown>>(method:MemoMethod,params?:Record<string,unknown>):Promise<T>;
 capabilities():Promise<{api_version:string;methods:Record<string,unknown>;scopes:string[];answer_style?:{id:string;label:string;instructions:string;revision:number};guide?:{file:string;location:string;available:boolean};visible?:{projects:{id:string;name:string;papers:number;connections:number;private_notes?:number}[]};unavailable?:{method:MemoMethod;reason:string;how:string}[];next?:(MemoCall&{why:string})[]}>;
 events(cursor?:number,limit?:number):Promise<MemoEvents>;
 wait(jobId:string,options?:{timeout?:number;interval?:number}):Promise<MemoJob>;
}
