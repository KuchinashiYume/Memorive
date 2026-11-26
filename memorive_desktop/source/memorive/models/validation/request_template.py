"""Typed substitutions for an optional native structured-chat body on the configured route."""
from collections.abc import Mapping


def validate_template(template):
    if (not isinstance(template, Mapping) or set(template) - {'body', 'text_pointer'}
            or not isinstance(template.get('body'), dict)):
        raise ValueError('API_REQUEST_TEMPLATE_INVALID')
    pointer = template.get('text_pointer', '')
    if not isinstance(pointer, str) or (pointer and not pointer.startswith('/')):
        raise ValueError('API_RESPONSE_POINTER_INVALID')
    return template


def render_body(template, *, model, prompt, schema, limit):
    slots = {'{{model}}': model, '{{prompt}}': prompt, '{{schema}}': schema,
             '{{messages}}': [{'role':'user', 'content':prompt}], '{{max_output_tokens}}': limit}

    def expand(node):
        if isinstance(node, dict):
            return {key: expand(value) for key, value in node.items()
                    if not (value == '{{max_output_tokens}}' and limit is None)}
        if isinstance(node, list):
            return [expand(value) for value in node]
        if isinstance(node, str):
            return slots.get(node, node)
        return node

    return expand(validate_template(template)['body'])


def output_binding(body, protocol):
    """Locate a limit in the provider envelope, ignoring similarly named schema or prompt data."""
    if protocol == 'GEMINI':
        config = body.get('generationConfig', {})
        if not isinstance(config, dict):
            raise ValueError('API_REQUEST_TEMPLATE_INVALID')
        return config, 'maxOutputTokens'
    fields = [name for name in ('max_tokens', 'max_output_tokens', 'max_completion_tokens') if name in body]
    if len(fields) > 1:
        raise ValueError('API_OUTPUT_LIMIT_AMBIGUOUS')
    return body, fields[0] if fields else None


def bind_template(body, *, model, protocol, default_field, limit):
    if protocol != 'GEMINI' and body.setdefault('model', model) != model:
        raise ValueError('API_REQUEST_TEMPLATE_MODEL_MISMATCH')
    target, field = output_binding(body, protocol)
    field = field or default_field
    if field in target:
        requested = target[field]
        if type(requested) is not int or requested < 1:
            raise ValueError('API_OUTPUT_LIMIT_INVALID')
        limit = min(requested, limit) if limit is not None else requested
    if protocol == 'ANTHROPIC' and (limit is None or field != 'max_tokens'):
        raise ValueError('API_OUTPUT_CAPACITY_REQUIRED')
    if limit is not None:
        target[field] = limit
        if protocol == 'GEMINI':
            body['generationConfig'] = target


def pointer_text(document, pointer):
    item = document
    try:
        for key in pointer[1:].split('/'):
            key = key.replace('~1','/').replace('~0','~')
            if isinstance(item, list):
                if not key.isdecimal():
                    raise ValueError('API_RESPONSE_POINTER_MISSING')
                item = item[int(key)]
            else:
                item = item[key]
    except (IndexError, KeyError, TypeError) as error:
        raise ValueError('API_RESPONSE_POINTER_MISSING') from error
    return item
