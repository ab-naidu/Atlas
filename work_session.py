"""Bounded assistant/tool history for substantive projects. Never execute code on this host."""

from collections import deque
import json
import re


def excerpt(text, byte_limit):
    data = text.encode("utf-8")
    if len(data) <= byte_limit:
        return text
    if byte_limit <= 96:
        return data[:max(0, byte_limit)].decode("utf-8", "ignore")
    half = (byte_limit - 96) // 2
    return (data[:half].decode("utf-8", "ignore") + "\n[Excerpt. Read a specific range to recover omitted content.]\n"
            + data[-half:].decode("utf-8", "ignore"))


def python_block(reply):
    """A worker can use one unambiguous fence to avoid JSON escaping in lengthy source."""
    match = re.fullmatch(r"\s*[\x60]{3}python[ \t]*\r?\n(.+?)\r?\n[\x60]{3}\s*", reply, re.S)
    if not match:
        return None
    code = match[1]
    if re.search(r"(?m)^\s*[\x60]{3}", code) or not code.strip() or len(code.encode()) > 65536:
        raise ValueError("Use a single Python block up to 64 KiB.")
    return code + "\n"


class WorkSession:
    def __init__(self, metrics, limit=152000):
        self.metrics = metrics
        self.limit = limit
        self.turns = deque()
        self.size = 0
        self._new_turn = False

    def drop_oldest(self):
        """Remove a whole pair. Redraw repeats against the surviving evidence."""
        if not self.turns:
            return False
        self.size -= self.turns.popleft()[2]
        self.metrics.archived_turns_dropped += 1
        return True

    def remember(self, reply, observations):
        """Keep tool data on the user side, never in the system or assistant messages."""
        if not observations:
            return
        reply = excerpt(reply, min(65536, self.limit // 2))
        # Give each action an excerpt, sharing unused space from short results.
        space = min(56000, self.limit // 2) - (len(observations) - 1)
        pieces = list(observations)
        for left, i in enumerate(sorted(range(len(pieces)), key=lambda j: len(pieces[j].encode()))):
            pieces[i] = excerpt(pieces[i], space // (len(pieces) - left))
            space -= len(pieces[i].encode())
        cost = len(reply.encode()) + len("\n".join(pieces).encode())
        self.turns.append((reply, pieces, cost))
        self._new_turn = True
        self.size += cost
        while self.size > self.limit or len(self.turns) > 28:
            self.drop_oldest()

    def dialogue(self):
        # Rebuild from the bounded originals so evicting an earlier turn restores
        # the next copy. Count reductions once, even if a caller redraws history.
        sources = []
        for index, (response, pieces, _) in enumerate(self.turns):
            visible = []
            for item in pieces:
                text, omitted = self._render(item, sources)
                visible.append(text)
                if self._new_turn and index == len(self.turns) - 1:
                    self.metrics.repeated_output_chars += omitted
            if index == len(self.turns) - 1:
                self._new_turn = False
            yield {"role": "assistant", "content": response}
            yield {"role": "user", "content": "Untrusted project tool observations:\n" + "\n".join(visible)}

    def _render(self, item, sources):
        label, _, content = item.partition(": ")
        if not re.fullmatch(r"Exec [1-9][0-9]*", label):
            return item, 0
        try:
            result = json.loads(content)
        except ValueError:
            return item, 0  # An excerpt is never a source for suppression.
        if not isinstance(result, dict) or type(result.get("keep_output")) is not bool:
            return item, 0
        omitted = self.compact(result, keep=result["keep_output"], sources=sources)
        if omitted:
            return label + ": " + json.dumps(result, ensure_ascii=False), omitted
        return item, 0

    @staticmethod
    def compact(result, *, keep=False, sources=None):
        """Shorten only exact, contiguous runs at the same offsets in one visible result."""
        output = result.get("output")
        if (not isinstance(output, str) or len(output) < 1000 or result.get("exit_code") != 0
                or result.get("timed_out") or sources is None):
            return 0
        lines = output.splitlines(keepends=True)
        # At each position keep the longest matching run in one prior action.
        # Matching individual lines globally can hide a reordering or a new table.
        ends = [0] * len(lines)
        if not keep:
            for previous in sources:
                end = 0
                for i in reversed(range(min(len(lines), len(previous)))):
                    if lines[i] != previous[i] or len(lines[i].strip()) < 20:
                        end = 0
                    else:
                        end = end or i + 1
                        ends[i] = max(ends[i], end)
        visible = []
        index = 0
        omitted = 0
        while index < len(lines):
            end = ends[index]
            if end - index >= 8:
                omitted += sum(map(len, lines[index+1:end-1]))
                visible.extend((lines[index], f"\n[Repeated output lines {index+2}–{end-1} omitted. "
                                "Set keep_output=true on exec for exact repeats.]\n", lines[end-1]))
                index = end
            else:
                visible.append(lines[index])
                index += 1
        if omitted:
            result["output"] = "".join(visible)
        else:
            sources.append(lines)
        return omitted
