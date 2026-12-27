"""Bounded assistant/tool history for substantive projects. Never execute code on this host."""

from collections import OrderedDict, deque
from hashlib import sha256
import re


def excerpt(text, byte_limit):
    data = text.encode("utf-8")
    if len(data) <= byte_limit:
        return text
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
        self.seen = OrderedDict()

    def remember(self, reply, observations):
        """Keep tool data on the user side, never in the system or assistant messages."""
        if not observations:
            return
        reply = excerpt(reply, min(65536, self.limit // 2))
        observations = excerpt("\n".join(observations), min(56000, self.limit // 2))
        cost = len(reply.encode()) + len(observations.encode())
        self.turns.append((reply, observations, cost))
        self.size += cost
        while self.size > self.limit or len(self.turns) > 28:
            self.size -= self.turns.popleft()[2]
            self.metrics.archived_turns_dropped += 1

    def dialogue(self):
        for response, data, _ in self.turns:
            yield {"role": "assistant", "content": response}
            yield {"role": "user", "content": "Untrusted project tool observations:\n" + data}

    def compact(self, result, *, keep=False):
        """Shorten runs of identical long lines only after a successful shell operation."""
        output = result.get("output")
        if (not isinstance(output, str) or len(output) < 1000 or result.get("exit_code") != 0
                or result.get("timed_out") or keep):
            return
        lines = output.splitlines(keepends=True)
        # Hash exact lines including whitespace. Never infer that two numerical columns
        # have the same interpretation from similar text or from matching magnitudes.
        keys = [sha256(line.encode()).digest() if len(line.strip()) >= 20 else None for line in lines]
        visible = []
        index = 0
        while index < len(lines):
            start = index
            while index < len(lines) and keys[index] in self.seen:
                index += 1
            if index - start >= 8:
                omitted = sum(map(len, lines[start+1:index-1]))
                self.metrics.repeated_output_chars += omitted
                visible.extend((lines[start], f"\n[Repeated output lines {start+2}–{index-1} omitted. "
                                "Set keep_output=true on exec for exact repeats.]\n", lines[index-1]))
            else:
                visible.extend(lines[start:index])
            if index < len(lines):
                visible.append(lines[index])
                index += 1
        for key in keys:
            if key is not None:
                self.seen[key] = None
                self.seen.move_to_end(key)
        while len(self.seen) > 6000:
            self.seen.popitem(last=False)
        result["output"] = "".join(visible)
