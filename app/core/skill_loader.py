"""
skill_loader.py —— 加载并解析项目根目录的 skill.md 文件

skill.md 格式：
  - ### task: 之前的所有内容为全局规则（每次请求必定注入）
  - ### task: <name> 开启一个任务级规则块（仅匹配时注入）

热重载：每次调用 load() 时检查文件 mtime，文件变化则自动重新解析，
        下次请求即可生效，无需重启服务。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

_DEFAULT_PATH = Path(__file__).parent.parent.parent / "skill.md"
_TASK_HEADER = re.compile(r"^###\s+task:\s*(.+)$", re.MULTILINE)


@dataclass
class SkillRule:
    name: str         # task 标签，如 "code_review"
    description: str  # 规则正文


@dataclass
class SkillConfig:
    global_rules: str
    task_rules: list[SkillRule]
    task_index: str = field(init=False)  # 供 LLM 匹配用的索引文本

    def __post_init__(self):
        self.task_index = "\n\n".join(
            f"[{r.name}]\n{r.description}" for r in self.task_rules
        )


def _parse(text: str) -> SkillConfig:
    first = _TASK_HEADER.search(text)
    global_part = text[: first.start()].strip() if first else text.strip()

    task_rules: list[SkillRule] = []
    matches = list(_TASK_HEADER.finditer(text))
    for i, m in enumerate(matches):
        name = m.group(1).strip()
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = re.sub(r"^---\s*$", "", text[start:end], flags=re.MULTILINE).strip()
        task_rules.append(SkillRule(name=name, description=body))

    return SkillConfig(global_rules=global_part, task_rules=task_rules)


class _SkillLoader:
    def __init__(self, path: Path = _DEFAULT_PATH):
        self._path = path
        self._mtime: float = -1.0
        self._config: SkillConfig | None = None

    def load(self) -> SkillConfig | None:
        """返回解析后的 SkillConfig；文件不存在返回 None。"""
        if not self._path.exists():
            return None
        mtime = self._path.stat().st_mtime
        if mtime != self._mtime:
            self._config = _parse(self._path.read_text(encoding="utf-8"))
            self._mtime = mtime
        return self._config


skill_loader = _SkillLoader()
