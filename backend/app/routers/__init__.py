"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。

测绘交付包的专用路由（成图记录/制备/成图资料）必须先于通用资源路由注册，
否则 /api/{module}/{entry_id} 会抢占 /api/survey_delivery/plottings 等路径。
"""
from __future__ import annotations

from app.routers import resource, survey_delivery

ROUTERS = [survey_delivery, resource]
