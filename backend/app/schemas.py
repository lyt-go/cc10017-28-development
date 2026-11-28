"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None


class PlottingPayload(BaseModel):
    """成图登记：首次成图给定端点清单，补测时只提交补测高程。"""
    剖面编号: str
    补测高程: dict[str, str] = Field(default_factory=dict)
    端点清单: list[dict[str, str]] = Field(default_factory=list)
    核验人: str = ""
    依据说明: str = ""


class PreparePayload(BaseModel):
    """制备交付包：成图批次为空时按该剖面最新有效批次制备。"""
    剖面编号: str
    成图批次: str | None = None
    接收人: str
    备注说明: str | None = None
