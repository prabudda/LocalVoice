"""Readable, local Markdown copies of discussion history."""
from html import escape
from pathlib import Path
import re
from panel_profiles import NAMES, LEGACY


def plain(value):
    # Treat model and web content as text, never embedded HTML or remote images.
    value = escape(' '.join(value.split()), quote=False)
    return re.sub(r'([\\`*_\[\]~|])', r'\\\1', value)


def filename(topic):
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', ' ', topic)
    stem = ' '.join(stem.split()).strip(' .') or 'Discussion'
    if re.match(r'^(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³]) *(?:\.|$)', stem, re.I):
        stem = '_' + stem
    return stem[:100].rstrip(' .')


def render(rows):
    start, _, topic = rows[0]
    panel = next((t for _, label, t in rows if label == 'Panel'), '')
    status = next((t for _, label, t in reversed(rows) if label == 'Session'),
                  'Partial record')
    lines = [f'# {plain(topic)}', '', f'**Started** {start}  ',
             f'**Last entry** {rows[-1][0]}  ', f'**Status** {plain(status)}  ',
             f'**Panel** {plain(panel)}', '']
    transcript, reviews, recent, votes, sources = [], [], [], [], []
    closing = []
    summary = proposal = ''
    for stamp, label, text in rows:
        if label in NAMES or label in LEGACY:
            transcript.extend([f'**{stamp[11:]} · {label}**', '', plain(text), ''])
            if label != 'Moderator':
                recent.append((label, text))
        elif label.startswith('Moderator · ') or label == 'Discussion notes':
            reviews.append((stamp, label, text))
            recent.clear()
        elif label.startswith(('Closing notice · ', 'Final comment · ')):
            closing.append(f'- **{plain(label.split(" · ", 1)[1])}** — {plain(text)}')
        elif label.startswith('Vote · '):
            votes.append(f'- **{plain(label[7:])}** — {plain(text)}')
        elif label.startswith('Final summary'):
            summary = text
        elif label == 'Closing proposal':
            proposal = text
        elif label == 'Sources':
            sources.extend([f'**{stamp[11:]}**', '',
                            *('    ' + part for part in text.splitlines()), ''])

    lines.extend(['## Key points', ''])
    if reviews:
        lines.extend([plain(reviews[-1][2]), ''])
    # Cover turns since the last cumulative review, including very short sessions.
    for speaker, text in recent:
        sentences = re.split(r'(?<=[.!?])\s+', text.strip())
        point = next((s for s in sentences if not s.endswith('?')), sentences[0])
        lines.append(f'- **{speaker}** — {plain(point)}')
    if not reviews and not recent:
        lines.append('No participant turns were recorded.')
    if closing:
        lines.extend(['', '## Final round', '', *closing])
    lines.extend(['', '## Final summary and conclusion', '',
                  plain(summary) if summary else 'No final summary was recorded.', ''])
    if proposal and not summary:
        lines.extend(['### Draft proposal', '', plain(proposal), ''])
    if votes:
        lines.extend(['### Votes on the proposal', '', *votes, ''])
    if reviews:
        lines.extend(['## Discussion notes', ''])
        for stamp, label, text in reviews:
            lines.extend([f'**{stamp[11:]} · {plain(label)}**', '', plain(text), ''])
    if transcript:
        lines.extend(['## Transcript', '', *transcript])
    if sources:
        lines.extend(['## Sources', '', *sources])
    return '\n'.join(lines).rstrip() + '\n'


def export(rows, folder):
    if not rows:
        raise ValueError('Discussion no longer available.')
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    content = render(rows)
    start, _, topic = rows[0]
    stem = filename(topic)
    stamp = start.replace(':', '-')
    for number in range(1, 10001):
        suffix = '' if number == 1 else f' ({number})'
        path = folder / f'{stem} - {stamp}{suffix}.md'
        try:
            stream = path.open('x', encoding='utf-8', newline='\n')
        except FileExistsError:
            continue
        try:
            with stream:
                stream.write(content)
        except OSError:
            path.unlink(missing_ok=True)
            raise
        return path
    raise FileExistsError('Too many files with this topic and timestamp.')
