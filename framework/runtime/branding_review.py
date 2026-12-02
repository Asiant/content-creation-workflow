#!/usr/bin/env python3
"""Pure validation primitives for branding review; no workflow transitions or approvals.

The helper must check live prerequisites and record leader decisions separately.
Hashes describe exact UTF-8 bytes between second-level Markdown headings.
"""
import hashlib
import json
import re

ITEMS = ('short_description', 'long_description', 'banner_tagline')
HEADINGS = {
    'short description': 'short_description',
    'long description': 'long_description',
    'banner tagline': 'banner_tagline',
    'banner tagline — required': 'banner_tagline',
    'banner tagline - required': 'banner_tagline',
}
COMPONENTS = ('brand_direction', 'channel_name', 'visual_direction', 'logo', 'banner')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def copy_items(data):
    """Return exact content bytes and SHA-256 for each uniquely headed item.

    The heading is excluded; all bytes up to the next heading are included,
    including line endings and blank lines. Empty items fail.
    An unsupported, missing, or duplicate required heading fails closed.
    """
    text = data.decode('utf-8')
    pattern = re.compile(r'^##[ \t]+([^\r\n]+)[ \t]*(?:\r?\n|$)', re.MULTILINE)
    heads = list(pattern.finditer(text))
    result = {}
    for index, head in enumerate(heads):
        label = head.group(1).strip().casefold()
        key = HEADINGS.get(label)
        if key is None:
            continue
        if key in result:
            raise ValueError('Duplicate copy heading: ' + key)
        end = heads[index + 1].start() if index + 1 < len(heads) else len(text)
        content = text[head.end():end]
        # The content is byte-exact; no whitespace normalisation is performed.
        if not content.strip():
            raise ValueError('Empty required copy item: ' + key)
        b = content.encode('utf-8')
        result[key] = {'content': content, 'sha256': digest(b)}
    missing = set(ITEMS) - result.keys()
    if missing:
        raise ValueError('Missing required copy headings: ' + ', '.join(sorted(missing)))
    return result


def shortlist_names(data):
    """Read candidate names from the first column of a Markdown table under ## Shortlist."""
    text = data.decode('utf-8')
    sections = list(re.finditer(r'^##[ \t]+([^\r\n]+)[ \t]*(?:\r?\n|$)', text, re.MULTILINE))
    matches = [i for i, x in enumerate(sections) if x.group(1).strip().casefold() == 'shortlist']
    if len(matches) != 1:
        raise ValueError('Expected exactly one ## Shortlist heading.')
    i = matches[0]
    end = sections[i + 1].start() if i + 1 < len(sections) else len(text)
    names = []
    for line in text[sections[i].end():end].splitlines():
        if not line.lstrip().startswith('|'):
            continue
        columns = line.strip().strip('|').split('|')
        first = columns[0].strip()
        if first.casefold() == 'name' or re.fullmatch(r'[:\- ]+', first):
            continue
        if first.startswith('**') and first.endswith('**'):
            first = first[2:-2].strip()
        if first:
            names.append(first)
    if not names or len(set(names)) != len(names):
        raise ValueError('Shortlist must contain unique names in a Markdown table.')
    return names


def validate_selection(data, value):
    if not value or value not in shortlist_names(data):
        raise ValueError('Selected name must exactly match a name in the shortlist table.')
    return value


def validate_manifest(document, expected):
    """Validate a JSON manifest embedded as a single fenced block in Markdown.

    expected is calculated by the workflow from approved snapshots, not from the
    document. It contains graph-approved component/version/hashes and exact copy
    item provenance. Any missing or mismatched value fails. Additional data is
    forbidden in the block to avoid ambiguity about what was checked.
    """
    text = document.decode('utf-8')
    blocks = re.findall(r'^```brand-manifest-json[ \t]*\r?\n(.*?)^```[ \t]*$', text, re.M | re.S)
    if len(blocks) != 1:
        raise ValueError('Package must contain exactly one brand-manifest-json fenced block.')
    def unique_pairs(pairs):
        obj = {}
        for k, v in pairs:
            if k in obj:
                raise ValueError('Duplicate manifest key: ' + k)
            obj[k] = v
        return obj
    try:
        actual = json.loads(blocks[0], object_pairs_hook=unique_pairs)
    except (json.JSONDecodeError, TypeError) as exc:
        raise ValueError('Invalid JSON manifest: ' + str(exc)) from exc
    if actual != expected:
        raise ValueError('Package manifest does not exactly match current approved component provenance.')
    return actual
