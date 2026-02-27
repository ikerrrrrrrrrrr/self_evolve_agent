"""
内部消息结构：供 trace 与后续多角色/路由使用。
每轮工具调用与结果都封装为带 cause_by/sent_from 的消息，便于持久化与 ACE 式反思。
"""
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class Message:
    """统一内部消息：content 为主内容，cause_by 表示由谁触发（工具名或 'user'/'llm'），sent_from 表示发送方。"""
    content: str
    role: str  # "user" | "ai" | "tool" | "system"
    cause_by: Optional[str] = None   # 触发者，如工具名、user、llm
    sent_from: Optional[str] = None  # 发送方，如 "tool"、"agent"
    send_to: Optional[str] = None    # 预留：接收方
    round_index: Optional[int] = None
    extra: dict = field(default_factory=dict)  # reasoning, tool_calls, args 等

    def to_trace_dict(self) -> dict:
        """序列化为 trace 中可 JSON 持久化的 dict。"""
        d: dict[str, Any] = {
            "role": self.role,
            "content": self.content,
            "cause_by": self.cause_by,
            "sent_from": self.sent_from,
            "send_to": self.send_to,
        }
        if self.round_index is not None:
            d["round"] = self.round_index
        if self.extra:
            d["extra"] = self.extra
        return d

    @classmethod
    def from_trace_dict(cls, d: dict) -> "Message":
        """从 trace 的 dict 反序列化。"""
        return cls(
            content=d.get("content", ""),
            role=d.get("role", "ai"),
            cause_by=d.get("cause_by"),
            sent_from=d.get("sent_from"),
            send_to=d.get("send_to"),
            round_index=d.get("round"),
            extra=d.get("extra", {}),
        )


def ai_message(content: str, round_index: int, reasoning: str = "", tool_calls: list = None) -> Message:
    """本轮 LLM 输出。"""
    return Message(
        content=content,
        role="ai",
        cause_by="llm",
        sent_from="agent",
        round_index=round_index,
        extra={"reasoning": reasoning[:2000] if reasoning else "", "tool_calls": tool_calls or []},
    )


def tool_request_message(tool_name: str, args: dict, round_index: int) -> Message:
    """工具调用请求（可与 ai_message 的 tool_calls 合并表示，这里仅用于需要单独一条时）。"""
    return Message(
        content="",
        role="ai",
        cause_by="llm",
        sent_from="agent",
        round_index=round_index,
        extra={"tool_name": tool_name, "args": args},
    )


def tool_response_message(tool_name: str, result: str, round_index: Optional[int] = None) -> Message:
    """工具返回。"""
    return Message(
        content=result[:2000] if len(result) > 2000 else result,
        role="tool",
        cause_by=tool_name,
        sent_from="tool",
        round_index=round_index,
    )
