"""Model requests: who a model is, what a call may ask for, how calls are sent and recorded.

  validation/          every model request of the app is sent here (LiveModelValidationRunner)
  execution/           a feature's run: profile frozen once, request sent once; retries (retry.py)
  calls/               call ledger, cancellable HTTP reads, proxy and TLS
  cli/                 command-line tools: Windows lookup, templates, running, verifying
  scheduling.py        which background task may run, and how many command-line calls at once
  capabilities.py      model kind from provider and name, and which workflow nodes take it
  endpoints.py         API protocols, base-URL rule, model-list URLs (Kimi: kimi_endpoint.py)
  request_options.py   saved options turned into provider parameters
  identity.py          the vendor and base model of a model id
  pricing.py           price estimates (price_registry.py, provider_aliases.py)
  output_limits.py     how large a reply may be
  answer_styles.py     the research answer style the user picks
  gateway/             transport of document and research work: providers, routing, prompts, cache
  local/               local model servers (Ollama and the like) found and checked
  channels/            receipts of model channel attempts
  cost_routing/        cost routing advice

The settings service holds the runner and serves it as settings.* calls. scheduling.py reads
CORE_WORKER_CAPACITY (documents/workflow/contracts.py). gateway/ still reaches into
desktop/settings (answer styles, research_prompt_cache.py) and exam scoring (routing_advisory.py).
"""
