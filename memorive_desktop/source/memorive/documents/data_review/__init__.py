"""Literature data review and a logic review the user chooses, reached from the window through review.*
(service.py): engine.py checks a paper's data without a model (processing and the inbox use it too),
logic.py runs the chosen model, store.py keeps state and reports. memorive/exams/data_anomaly.py is
the exam built on it; health.py checks a built executable.
"""

from memorive.documents.data_review.engine import ENGINE_VERSION, analyze

__all__ = ['ENGINE_VERSION', 'analyze']
