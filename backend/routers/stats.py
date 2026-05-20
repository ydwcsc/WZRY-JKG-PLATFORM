from fastapi import APIRouter, Query
from database import supabase
from typing import Optional
from datetime import datetime, timedelta
from collections import defaultdict

router = APIRouter()

POSITIONS = ["对抗路", "发育路", "打野", "中路", "辅助"]

# 所有可用指标及其元数据（用于雷达图归一化方向判断）
METRIC_META: dict[str, dict] = {
    "kda":            {"label": "KDA",        "higher_is_better": True},
    "win_rate":       {"label": "胜率(%)",     "higher_is_better": True},
    "avg_damage":     {"label": "场均伤害",    "higher_is_better": True},
    "avg_gold":       {"label": "场均经济",    "higher_is_better": True},
    "damage_share":   {"label": "输出占比(%)", "higher_is_better": True},
    "gold_share":     {"label": "经济占比(%)", "higher_is_better": True},
    "participation":  {"label": "参团率(%)",  "higher_is_better": True},
    "gold_to_damage": {"label": "经济转输出", "higher_is_better": True},
    "total_kills":    {"label": "总击杀",     "higher_is_better": True},
    "total_assists":  {"label": "总助攻",     "higher_is_better": True},
    "total_deaths":   {"label": "总死亡",     "higher_is_better": False},
    "games":          {"label": "出场次数",   "higher_is_better": True},
    "avg_score":      {"label": "场均评分",    "higher_is_better": True},
    "mvp_count":      {"label": "MVP数量",    "higher_is_better": True},
}


# ── 计算辅助 ──────────────────────────────────────────────────────────────────

def _get_session_totals(session_ids: list[int]) -> dict[int, dict]:
    """获取指定场次的队伍总击杀/总伤害/总金币，用于计算份额类指标。"""
    if not session_ids:
        return {}
    result = (
        supabase.table("player_stats")
        .select("session_id, kills, damage, gold")
        .in_("session_id", session_ids)
        .execute()
    )
    totals: dict = defaultdict(lambda: {"kills": 0, "damage": 0, "gold": 0})
    for r in result.data:
        sid = r["session_id"]
        totals[sid]["kills"]  += r["kills"]
        totals[sid]["damage"] += r["damage"]
        totals[sid]["gold"]   += r["gold"]
    return dict(totals)


def _empty_metrics() -> dict:
    return {
        "games": 0, "wins": 0, "win_rate": 0.0,
        "total_kills": 0, "total_deaths": 0, "total_assists": 0,
        "kda": 0.0, "avg_damage": 0, "avg_gold": 0,
        "damage_share": 0.0, "gold_share": 0.0,
        "participation": 0.0, "gold_to_damage": 0.0,
        "mvp_count": 0,
        "rating_top": 0, "rating_gold": 0, "rating_silver": 0, "rating_bronze": 0,
    }


def _compute_metrics(rows: list[dict], session_totals: dict) -> dict:
    """
    计算一批 player_stats 行的所有指标。
    rows 的每行须包含通过 supabase join 带进来的 sessions.result 字段。
    """
    n = len(rows)
    if n == 0:
        return _empty_metrics()

    wins       = sum(1 for r in rows if r.get("sessions", {}).get("result") == "win")
    total_k    = sum(r["kills"]   for r in rows)
    total_d    = sum(r["deaths"]  for r in rows)
    total_a    = sum(r["assists"] for r in rows)
    total_dmg  = sum(r["damage"]  for r in rows)
    total_gold = sum(r["gold"]    for r in rows)
    mvp_count  = sum(1 for r in rows if r.get("mvp"))

    rating_counts = {"顶级": 0, "金牌": 0, "银牌": 0, "铜牌": 0}
    for r in rows:
        rating = r.get("rating") or ""
        for key in rating_counts:
            if key in rating:
                rating_counts[key] += 1
                break

    # 份额类指标：每场单独算，再平均
    sum_participation = sum_dmg_share = sum_gold_share = 0.0
    valid_n = 0
    for r in rows:
        team = session_totals.get(r["session_id"], {})
        tk = team.get("kills", 0)
        td = team.get("damage", 0)
        tg = team.get("gold", 0)
        if tk or td or tg:
            valid_n += 1
            if tk: sum_participation += (r["kills"] + r["assists"]) / tk * 100
            if td: sum_dmg_share     += r["damage"] / td * 100
            if tg: sum_gold_share    += r["gold"]   / tg * 100

    vn = valid_n or 1

    return {
        "games":          n,
        "wins":           wins,
        "win_rate":       round(wins / n * 100, 1),
        "total_kills":    total_k,
        "total_deaths":   total_d,
        "total_assists":  total_a,
        "kda":            round((total_k + total_a) / max(total_d, 1), 2),
        "avg_damage":     round(total_dmg  / n),
        "avg_gold":       round(total_gold / n),
        "damage_share":   round(sum_dmg_share     / vn, 1),
        "gold_share":     round(sum_gold_share    / vn, 1),
        "participation":  round(sum_participation / vn, 1),
        "gold_to_damage": round(total_dmg / total_gold * 100, 1) if total_gold else 0.0,
        "avg_score":      round(sum(r.get("score", 0) for r in rows) / n, 1),
        "mvp_count":      mvp_count,
        "rating_top":     rating_counts["顶级"],
        "rating_gold":    rating_counts["金牌"],
        "rating_silver":  rating_counts["银牌"],
        "rating_bronze":  rating_counts["铜牌"],
    }


def _bucket_date(date_str: str, granularity: str) -> str:
    """将日期按粒度归入时间桶。"""
    d = datetime.strptime(date_str, "%Y-%m-%d")
    if granularity == "week":
        monday = d - timedelta(days=d.weekday())
        return monday.strftime("%Y-%m-%d")
    if granularity == "month":
        return d.strftime("%Y-%m")
    return date_str  # day


def _apply_date_filter(rows: list[dict], start_date: Optional[str], end_date: Optional[str]) -> list[dict]:
    if start_date:
        rows = [r for r in rows if r["sessions"]["date"] >= start_date]
    if end_date:
        rows = [r for r in rows if r["sessions"]["date"] <= end_date]
    return rows


# ── 原有端点（保持兼容）──────────────────────────────────────────────────────

@router.get("/team")
def get_team_stats():
    """战队整体数据：总场次、胜率、近期战绩"""
    sessions = (
        supabase.table("sessions")
        .select("*")
        .order("date", desc=True)
        .order("game_sequence", desc=True)
        .execute()
    )
    total = len(sessions.data)
    wins = sum(1 for s in sessions.data if s["result"] == "win")
    return {
        "total_games": total,
        "wins": wins,
        "losses": total - wins,
        "win_rate": round(wins / total * 100, 1) if total else 0,
        "recent_games": sessions.data[:10],
    }


@router.get("/members")
def get_all_members_stats():
    """全员数据汇总（出勤率、KDA、场均伤害）"""
    members = supabase.table("members").select("id, name, color, join_date, game_ids").execute()
    total_games = supabase.table("sessions").select("id", count="exact").execute().count or 0

    result = []
    for m in members.data:
        stats = (
            supabase.table("player_stats")
            .select("kills, deaths, assists, damage")
            .eq("member_id", m["id"])
            .execute()
        )
        attended = len(stats.data)
        if attended == 0:
            result.append({**m, "attended": 0, "attendance_rate": 0.0, "kda": 0.0, "avg_damage": 0})
            continue

        k = sum(s["kills"]   for s in stats.data)
        d = sum(s["deaths"]  for s in stats.data)
        a = sum(s["assists"] for s in stats.data)
        result.append({
            **m,
            "attended":        attended,
            "attendance_rate": round(attended / total_games * 100, 1) if total_games else 0,
            "kda":             round((k + a) / max(d, 1), 2),
            "avg_damage":      int(sum(s["damage"] for s in stats.data) / attended),
            "total_kills":     k,
            "total_deaths":    d,
            "total_assists":   a,
        })

    result.sort(key=lambda x: x["attendance_rate"], reverse=True)
    return result


@router.get("/member/{member_id}")
def get_member_detail(member_id: int):
    """单人基础数据（兼容旧版）：近期战绩、英雄使用"""
    member = supabase.table("members").select("*").eq("id", member_id).single().execute()
    stats = (
        supabase.table("player_stats")
        .select("*, sessions(date, result, game_sequence)")
        .eq("member_id", member_id)
        .order("session_id", desc=True)
        .execute()
    )

    hero_map: dict[str, dict] = {}
    for s in stats.data:
        hero = s.get("hero") or "未知"
        if hero not in hero_map:
            hero_map[hero] = {"hero": hero, "count": 0, "wins": 0}
        hero_map[hero]["count"] += 1
        if s["sessions"]["result"] == "win":
            hero_map[hero]["wins"] += 1

    heroes = sorted(
        [{**v, "win_rate": round(v["wins"] / v["count"] * 100, 1)} for v in hero_map.values()],
        key=lambda x: -x["count"],
    )

    total = len(stats.data)
    wins  = sum(1 for s in stats.data if s["sessions"]["result"] == "win")
    return {
        "member":       member.data,
        "total_games":  total,
        "wins":         wins,
        "win_rate":     round(wins / total * 100, 1) if total else 0,
        "heroes":       heroes,
        "recent_games": stats.data[:30],
    }


@router.get("/recent")
def get_recent_games(limit: int = 20):
    """近期对局列表（含每人数据）"""
    sessions = (
        supabase.table("sessions")
        .select("*, player_stats(*, members(name, color))")
        .order("date", desc=True)
        .order("game_sequence", desc=True)
        .limit(limit)
        .execute()
    )
    return sessions.data


# ── 新端点 ────────────────────────────────────────────────────────────────────

@router.get("/member/{member_id}/detailed")
def get_member_detailed(
    member_id: int,
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end_date:   Optional[str] = Query(None, description="YYYY-MM-DD"),
):
    """
    成员综合数据：整体指标 + 按位置分解 + 按账号分解（多号成员）。
    时间范围可选，默认全时间段。
    """
    member = supabase.table("members").select("*").eq("id", member_id).single().execute()

    all_stats = (
        supabase.table("player_stats")
        .select("*, sessions(date, result, game_sequence)")
        .eq("member_id", member_id)
        .order("session_id", desc=True)
        .execute()
    )
    rows = _apply_date_filter(all_stats.data, start_date, end_date)

    if not rows:
        return {
            "member":      member.data,
            "overall":     _empty_metrics(),
            "by_position": {},
            "by_game_id":  {},
        }

    session_ids = list({r["session_id"] for r in rows})
    session_totals = _get_session_totals(session_ids)

    # 整体
    overall = _compute_metrics(rows, session_totals)

    # 按位置
    by_position = {}
    for pos in POSITIONS:
        pos_rows = [r for r in rows if r.get("position") == pos]
        if pos_rows:
            pos_sids   = list({r["session_id"] for r in pos_rows})
            pos_totals = {sid: session_totals[sid] for sid in pos_sids if sid in session_totals}
            by_position[pos] = _compute_metrics(pos_rows, pos_totals)

    # 按账号（多号成员）
    by_game_id = {}
    game_ids = member.data.get("game_ids", [])
    if len(game_ids) > 1:
        for gid in game_ids:
            gid_rows = [r for r in rows if r.get("game_id") == gid]
            if gid_rows:
                gid_sids   = list({r["session_id"] for r in gid_rows})
                gid_totals = {sid: session_totals[sid] for sid in gid_sids if sid in session_totals}
                by_game_id[gid] = _compute_metrics(gid_rows, gid_totals)

    return {
        "member":      member.data,
        "overall":     overall,
        "by_position": by_position,
        "by_game_id":  by_game_id,
    }


@router.get("/member/{member_id}/trend")
def get_member_trend(
    member_id:   int,
    metric:      str = Query("kda",  description="指标名，见 METRIC_META"),
    granularity: str = Query("week", description="day | week | month"),
    start_date:  Optional[str] = Query(None),
    end_date:    Optional[str] = Query(None),
):
    """
    成员指标趋势折线图数据。
    按日/周/月聚合后，对每个时间桶计算指定指标。
    """
    if metric not in METRIC_META:
        return {"error": f"未知指标 {metric}，可选：{list(METRIC_META.keys())}"}

    all_stats = (
        supabase.table("player_stats")
        .select("*, sessions(date, result, game_sequence)")
        .eq("member_id", member_id)
        .execute()
    )
    rows = _apply_date_filter(all_stats.data, start_date, end_date)

    if not rows:
        return {"labels": [], "values": [], "metric": metric, "metric_label": METRIC_META[metric]["label"]}

    # 获取所有 session 的队伍汇总（一次查询，避免 N+1）
    all_sids = list({r["session_id"] for r in rows})
    session_totals = _get_session_totals(all_sids)

    # 按时间桶分组
    buckets: dict[str, list] = defaultdict(list)
    for r in rows:
        key = _bucket_date(r["sessions"]["date"], granularity)
        buckets[key].append(r)

    labels, values = [], []
    for key in sorted(buckets.keys()):
        m = _compute_metrics(buckets[key], session_totals)
        labels.append(key)
        values.append(m.get(metric, 0))

    return {
        "labels":       labels,
        "values":       values,
        "metric":       metric,
        "metric_label": METRIC_META[metric]["label"],
        "granularity":  granularity,
    }


@router.get("/radar")
def get_radar_data(
    member_ids: str = Query(..., description="逗号分隔的成员 ID，如 1,2,3"),
    metrics:    str = Query(..., description="逗号分隔的指标名，如 kda,damage_share"),
    start_date: Optional[str] = Query(None),
    end_date:   Optional[str] = Query(None),
):
    """
    雷达图数据。
    返回每位成员的原始值和 0-100 归一化值（基于所选成员的 min-max），
    以及团队平均线（归一化后的均值）。
    """
    id_list     = [int(x.strip()) for x in member_ids.split(",") if x.strip()]
    metric_list = [m.strip() for m in metrics.split(",") if m.strip() and m.strip() in METRIC_META]

    if not id_list or not metric_list:
        return {"error": "member_ids 或 metrics 无效"}

    member_data = []

    for mid in id_list:
        member = supabase.table("members").select("id, name, color").eq("id", mid).single().execute()
        all_stats = (
            supabase.table("player_stats")
            .select("*, sessions(date, result, game_sequence)")
            .eq("member_id", mid)
            .execute()
        )
        rows = _apply_date_filter(all_stats.data, start_date, end_date)
        sids = list({r["session_id"] for r in rows})
        session_totals = _get_session_totals(sids)
        computed = _compute_metrics(rows, session_totals)
        raw_values = [computed.get(m, 0) for m in metric_list]

        member_data.append({
            "member":     member.data,
            "raw_values": raw_values,
        })

    # 先算选中成员的归一化
    n_metrics = len(metric_list)
    for i, m_key in enumerate(metric_list):
        vals = [d["raw_values"][i] for d in member_data]
        lo, hi = min(vals), max(vals)
        invert = not METRIC_META[m_key]["higher_is_better"]

        for d in member_data:
            v = d["raw_values"][i]
            if hi > lo:
                norm = (v - lo) / (hi - lo) * 100
                if invert:
                    norm = 100 - norm
            else:
                norm = 50.0
            d.setdefault("normalized_values", []).append(round(norm, 1))

    # ── 全队平均值（所有成员，不限于选中的） ──
    all_member_ids = [m["id"] for m in supabase.table("members").select("id").execute().data]
    team_raw_values = []
    for amid in all_member_ids:
        stats = (
            supabase.table("player_stats")
            .select("*, sessions(date, result, game_sequence)")
            .eq("member_id", amid)
            .execute()
        )
        rows = _apply_date_filter(stats.data, start_date, end_date)
        if not rows:
            continue
        sids = list({r["session_id"] for r in rows})
        session_totals = _get_session_totals(sids)
        computed = _compute_metrics(rows, session_totals)
        team_raw_values.append([computed.get(m, 0) for m in metric_list])

    team_avg_raw = []
    for i in range(n_metrics):
        vals = [m[i] for m in team_raw_values]
        team_avg_raw.append(round(sum(vals) / len(vals), 1) if vals else 0)

    # 将全队平均归一化（用选中成员的 min-max 范围，再裁剪到 0-100）
    team_avg_normalized = []
    for i, m_key in enumerate(metric_list):
        v = team_avg_raw[i]
        sel_vals = [d["raw_values"][i] for d in member_data]
        lo, hi = min(sel_vals), max(sel_vals)
        invert = not METRIC_META[m_key]["higher_is_better"]
        if hi > lo:
            norm = (v - lo) / (hi - lo) * 100
            if invert:
                norm = 100 - norm
        else:
            norm = 50.0
        team_avg_normalized.append(round(max(0, min(120, norm)), 1))

    return {
        "metrics":                metric_list,
        "metric_labels":          [METRIC_META[m]["label"] for m in metric_list],
        "members": [
            {
                "member":            d["member"],
                "raw_values":        d["raw_values"],
                "normalized_values": d["normalized_values"],
            }
            for d in member_data
        ],
        "team_average_raw":       team_avg_raw,
        "team_average_normalized": team_avg_normalized,
    }


@router.get("/metrics")
def get_available_metrics():
    """返回所有可用指标列表（供前端下拉菜单使用）。"""
    return [{"key": k, **v} for k, v in METRIC_META.items()]
