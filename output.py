import builtins
import re
import shutil

ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
WHITESPACE = re.compile(r"(\s+)")
NEWLINE = re.compile(r"(\r\n|\r|\n)")


def _visible_width(text):
    return len(ANSI_ESCAPE.sub("", text))


def _split_long_word(word, width):
    parts = []
    current = []
    column = 0
    index = 0

    while index < len(word):
        escape = ANSI_ESCAPE.match(word, index)
        if escape:
            current.append(escape.group())
            index = escape.end()
            continue

        current.append(word[index])
        column += 1
        index += 1
        if column >= width and index < len(word):
            parts.append("".join(current))
            current = []
            column = 0

    if current or not parts:
        parts.append("".join(current))
    return parts


def _wrap_ansi(text, width):
    if width < 1:
        return text

    lines = []
    current = []
    column = 0
    pending_space = ""

    for token in WHITESPACE.split(text):
        if not token:
            continue

        if token.isspace():
            for segment in NEWLINE.split(token):
                if segment in ("\n", "\r", "\r\n"):
                    lines.append("".join(current).rstrip())
                    current = []
                    column = 0
                    pending_space = ""
                else:
                    pending_space += segment
            continue

        word_width = _visible_width(token)
        space_width = len(pending_space)
        if current and column + space_width + word_width > width:
            lines.append("".join(current).rstrip())
            current = []
            column = 0
            pending_space = ""

        if pending_space:
            current.append(pending_space)
            column += len(pending_space)
            pending_space = ""

        if word_width > width:
            if current and column:
                lines.append("".join(current).rstrip())
                current = []
                column = 0
            parts = _split_long_word(token, width)
            lines.extend(parts[:-1])
            current = [parts[-1]]
            column = _visible_width(parts[-1])
        else:
            current.append(token)
            column += word_width

    if pending_space:
        current.append(pending_space)
    if current or not lines or text.endswith(("\n", "\r")):
        lines.append("".join(current))

    return "\n".join(lines)


def _terminal_width():
    return max(1, shutil.get_terminal_size(fallback=(80, 24)).columns)


def print(*values, sep=" ", end="\n", file=None, flush=False):
    message = sep.join(str(value) for value in values)
    builtins.print(
        _wrap_ansi(message, _terminal_width()),
        end=end,
        file=file,
        flush=flush,
    )


def input(prompt=""):
    wrapped_prompt = _wrap_ansi(str(prompt), _terminal_width())
    return builtins.input(wrapped_prompt)
