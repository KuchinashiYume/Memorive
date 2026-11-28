"""Runs the model chosen in Settings for a feature (research Q&A, reports, AI briefing, embeddings,
picture transcription) in two settings-service calls:
- freeze(run_id, profile_ref): copies the profile into <snapshot id>.json, named by its content
  hash, so later settings changes do not touch the run
- execute(snapshot_id, ...): creates <snapshot id>.attempt.json first and never removes it, so a
  snapshot is never sent twice, even after a crash; counts the call (calls/ledger.py) and keeps
  <snapshot id>.result.json
runs.py has the run kinds, retry.py the retry rules (shared with documents/workflow/model_bridge.py).
The settings controller serves them as settings.research_chat_freeze / _execute and the like;
validation/runner.py sends the request.
"""
from memorive.models.execution.runs import AIBriefingExecution, ReportProfileExecution, ResearchChatExecution, ResearchEmbeddingExecution

__all__ = ["AIBriefingExecution", "ReportProfileExecution", "ResearchChatExecution", "ResearchEmbeddingExecution"]
