"""Binds the saved model profiles and the user's answer style to the stdio process without opening a window."""
import json
from pathlib import Path

def desktop_profile(workspace_root):
    path=workspace_root/'desktop_binding.json'
    if not path.exists():
        return
    binding=json.loads(path.read_text(encoding='utf-8'))
    profile=Path(binding['profile_root']).resolve(strict=True)
    from memorive.platform.folders.policy import ProfileFolderManager
    folders=ProfileFolderManager(profile)
    if (folders.path_for('WORKSPACE')/'research_workspace').resolve()!=workspace_root.resolve():
        raise ValueError('MEMO_PROFILE_BINDING_MISMATCH')
    if not folders.path_for('SETTINGS').is_dir():
        raise ValueError('MEMO_PROFILE_NOT_INITIALIZED')
    return profile

def settings_for(root):
    profile=desktop_profile(root)
    if profile is None:
        return None, None
    from memorive.desktop.service.service_main import build_settings_controller
    from memorive.desktop.settings.service_adapter import SettingsServiceAdapter
    return profile, SettingsServiceAdapter(build_settings_controller(profile))

def bind(workspace, *, settings=None):
    profile,service=settings if settings is not None else settings_for(workspace.store.root)
    if profile is None:
        return
    if settings is None:  # binding an already open workspace
        from memorive.research.workspace.service import preference_readers
        readers=preference_readers(service)
        workspace.user_preferences_get=readers['user_preferences_get']
        workspace.language_settings_get=readers['language_settings_get']
    from memorive.platform.folders.policy import ProfileFolderManager
    folders=ProfileFolderManager(profile)
    from memorive.desktop.service.service_main import LocalModelProductController
    from memorive.research.reports.models import processing_embedding,processing_enabled,profiles_offered
    local_models=LocalModelProductController(profile.parent/'local_models')
    def catalog(capability='CHAT'):
        # The same saved settings and local models the desktop reads, without the desktop host.
        return profiles_offered(service,local_models,capability)
    def execute(*,profile_ref,prompt,job_id,response_schema):
        snap=service.call('settings.research_chat_freeze',{'run_id':job_id,'profile_ref':profile_ref})
        result=service.call('settings.research_chat_execute',{'snapshot_id':snap['snapshot_id'],'prompt':prompt,'response_schema':response_schema})
        from memorive.research.workspace.model_receipts import verified_result
        return verified_result(result,snap)
    def embed(*,profile_ref,inputs,job_id):
        snap=service.call('settings.research_embedding_freeze',{'run_id':job_id,'profile_ref':profile_ref})
        return service.call('settings.research_embedding_execute',{'snapshot_id':snap['snapshot_id'],'inputs':inputs})
    workspace.catalog=lambda:catalog()
    workspace.embedding_catalog=lambda:catalog('EMBEDDING')
    workspace.processing_enabled=lambda: processing_enabled(service)
    from memorive.desktop.settings.first_card import has_writer
    workspace.has_card_writer=lambda: has_writer(service.call('settings.revert',{})['settings'])
    workspace.processing_embedding=lambda:processing_embedding(service,local_models)
    from memorive.documents.processing.chunk_vectors import file_in
    workspace.chunk_vectors=file_in(folders.path_for('Core_RUNTIME'))
    from memorive.research.ranking.research_rule import bind as bind_rules
    bind_rules(workspace,service)
    workspace.index.rank_model=execute
    workspace.embedding_model=embed
    workspace.index.profile_identity=lambda ref:next((r['binding_hash'] for r in workspace.catalog()+workspace.embedding_catalog() if r['profile_ref']==ref and r['eligible']),None)
