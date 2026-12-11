"""Trusted desktop binding; external agents receive the read/propose surface."""
from memorive.research.workspace.service import ResearchWorkspace

ANSWER_SCHEMA={'type':'object','properties':{'answer':{'type':'string'},'citations':{'type':'array','items':{'type':'string'}},'needs_agent':{'type':'boolean'}},'required':['answer','citations','needs_agent'],'additionalProperties':False}

ANSWER_SCHEMA['properties']['knowledge_draft']={'anyOf':[{'type':'null'},{'type':'object','properties':{
    'title':{'type':'string'},'claim':{'type':'string'},'scope':{'type':'string'},'limitations':{'type':'string'},
    'evidence_ids':{'type':'array','items':{'type':'string'}}},'required':['title','claim','scope','limitations','evidence_ids'],'additionalProperties':False}]}
ANSWER_SCHEMA['properties']['research_notes']={'type':'array','maxItems':8,'items':{'type':'object','properties':{
    'kind':{'type':'string','enum':['question','hypothesis','judgment','open_question','next_step']},
    'quote':{'type':'string'},'evidence_ids':{'type':'array','items':{'type':'string'}}},
    'required':['kind','quote','evidence_ids'],'additionalProperties':False}}

def create(*, service, library, local_models, profile_root, workspace_root, desktop_call, stage_inbox_paths):
    """The desktop's research workspace, wired to:
    - service: the settings service client (settings, model profiles, model calls)
    - library: the library controller, to add processed papers to a project
    - local_models: the local model registry, or None
    - profile_root: the user profile folder, recorded for headless_models.py
    - workspace_root: the folder of the workspace's store
    - desktop_call, stage_inbox_paths: ProductApi methods a connected app's files and attachments taken into the
      library go through
    """
    from memorive.research.reports.models import processing_embedding,processing_enabled,profiles_offered
    def interest_get():
        return service.call('settings.research_get',{})['config']['use_recent_interests']
    def interest_set(enabled):
        state=service.call('settings.research_get',{})
        service.call('settings.research_save',{'config':dict(state['config'],use_recent_interests=enabled),'expected_revision':state['revision']})
    def catalog():
        return [r for r in profiles_offered(service,local_models) if r['profile_kind'] in {'API','LOCAL','CLI'}]
    def execute(*,profile_ref,prompt,job_id,response_schema=ANSWER_SCHEMA,light=False):
        snap=service.call('settings.research_chat_freeze',{'run_id':job_id,'profile_ref':profile_ref,**({'light':True} if light else {})})
        # Kept on the job, so that a result that arrives just before a crash can still be saved after it.
        workspace.note_model_snapshot(job_id,snap)
        # Route and exact model are frozen server-side; the browser never supplies credentials.
        result=service.call('settings.research_chat_execute',{'snapshot_id':snap['snapshot_id'],'prompt':prompt,'response_schema':response_schema})
        from memorive.research.workspace.model_receipts import verified_result
        return verified_result(result,snap)
    def model(**kwargs):return execute(**kwargs)
    def vision(*,profile_ref,image_bytes,mime_type,job_id):
        import base64
        snap=service.call('settings.research_chat_freeze',{'run_id':job_id,'profile_ref':profile_ref})
        return service.call('settings.research_image_execute',{'snapshot_id':snap['snapshot_id'],
            'image_base64':base64.b64encode(image_bytes).decode('ascii'),'mime_type':mime_type})
    workspace=ResearchWorkspace(workspace_root,model=model,catalog=catalog,recover=True,
        interest_get=interest_get,interest_set=interest_set,vision=vision,
        user_preferences_get=lambda:service.call('settings.user_get',{}),
        language_settings_get=lambda:service.call('settings.get_state',{}))
    def embedding_catalog():
        return [r for r in profiles_offered(service,local_models,'EMBEDDING') if r['profile_kind'] in {'API','LOCAL'}]
    def embedding(*,profile_ref,inputs,job_id):
        snap=service.call('settings.research_embedding_freeze',{'run_id':job_id,'profile_ref':profile_ref})
        return service.call('settings.research_embedding_execute',{'snapshot_id':snap['snapshot_id'],'inputs':inputs})
    from memorive.research.ranking.research_rule import bind as bind_rules
    bind_rules(workspace,service)
    workspace.agent_model=execute
    workspace.words_model=lambda **request: execute(**request,light=True)
    workspace.index.rank_model=execute
    workspace.embedding_model=embedding
    workspace.embedding_catalog=embedding_catalog
    workspace.processing_enabled=lambda: processing_enabled(service)
    from memorive.desktop.settings.first_card import has_writer
    workspace.has_card_writer=lambda: has_writer(service.call('settings.revert',{})['settings'])
    workspace.processing_embedding=lambda: processing_embedding(service,local_models)
    from memorive.documents.processing.chunk_vectors import file_in
    from memorive.platform.folders.policy import ProfileFolderManager
    workspace.chunk_vectors=file_in(ProfileFolderManager(profile_root).path_for('Core_RUNTIME'))
    workspace.index.profile_identity=lambda ref: next((r['binding_hash'] for r in catalog()+embedding_catalog() if r['profile_ref']==ref and r['eligible']),None)
    import json
    (workspace.store.root/'desktop_binding.json').write_text(json.dumps({'profile_root':str(profile_root)},ensure_ascii=False),encoding='utf-8')
    from memorive.research.workspace.library_bridge import bind
    bind(workspace,library)
    from memorive.research.workspace.desktop_connections import bind as bind_connections
    bind_connections(workspace,library=library,service=service,desktop_call=desktop_call,stage_inbox_paths=stage_inbox_paths,
        local_models=local_models)
    from memorive.research.workspace.library_intake import LibraryIntake
    def job_state(job_id):
        job=service.call('get_job',{'job_id':job_id})
        return job.get('control_state',job.get('job_control_state'))
    workspace.library_intake=LibraryIntake(workspace,desktop_call=desktop_call,stage_inbox_paths=stage_inbox_paths,job_state=job_state)
    # Folders bound to a project whose link still names the memory folder of before the data folder moved.
    from memorive.research.workspace.project_folders import start_following
    start_following(workspace)
    # Answers whose model call finished before the app was closed are saved now, from the kept result.
    workspace.finish_answers_received_before_restart(
        lambda snap:service.call('settings.research_chat_result',{'snapshot_id':snap['snapshot_id']}))
    return workspace
