import json
import asyncio
from difflib import SequenceMatcher
from typing import List, Optional
from fastapi import APIRouter, UploadFile, File, Form, Depends, HTTPException
from database import supabase
from services.vision import extract_game_data, scan_screenshot
from services.hero_positions import infer_positions, get_known_heroes
from auth import verify_password

FUZZY_THRESHOLD = 0.7  # 相似度阈值：4个字符中1个错 ≈ 0.75

router = APIRouter()


def get_all_members() -> list[dict]:
    """获取所有成员（含 game_ids），带简单内存缓存避免重复查询"""
    result = supabase.table("members").select("id, game_ids").execute()
    return result.data


def find_member_id(game_id: str, members: Optional[list[dict]] = None) -> tuple[Optional[int], Optional[str]]:
    """
    根据游戏 ID 查找成员 ID，支持模糊匹配（相似度 >= FUZZY_THRESHOLD）。
    返回 (member_id, matched_game_id)；未匹配返回 (None, None)。
    """
    if members is None:
        members = get_all_members()

    best_member_id = None
    best_matched_id = None
    best_score = 0.0

    for member in members:
        for known_id in member["game_ids"]:
            if game_id == known_id:
                return member["id"], known_id
            score = SequenceMatcher(None, game_id, known_id).ratio()
            if score > best_score:
                best_score = score
                best_member_id = member["id"]
                best_matched_id = known_id

    if best_score >= FUZZY_THRESHOLD:
        return best_member_id, best_matched_id
    return None, None


MATCH_THRESHOLD = 0.75  # 模糊匹配阈值：用于判断 game_id 是否属于已知成员


def match_our_team(players: list[dict], members: Optional[list[dict]] = None) -> list[dict]:
    """
    从全部 10 名玩家的平铺列表中，通过 game_id 精确/模糊匹配识别我方 5 人。

    匹配策略：
    1. 优先精确匹配（game_id 完全等于已知成员任一账号）
    2. 不足 5 人时用模糊匹配补全（SequenceMatcher >= MATCH_THRESHOLD）
    3. 去重：同一成员只保留匹配度最高的那个
    4. 返回最多 5 人，按匹配度降序排列
    """
    if members is None:
        members = get_all_members()

    # 为每名玩家找最佳匹配成员
    scored = []
    for player in players:
        game_id = player.get("game_id", "")
        best_member_id = None
        best_known_id = None
        best_score = 0.0
        is_exact = False

        for member in members:
            for known_id in member["game_ids"]:
                if game_id == known_id:
                    best_member_id = member["id"]
                    best_known_id = known_id
                    best_score = 1.0
                    is_exact = True
                    break
                score = SequenceMatcher(None, game_id, known_id).ratio()
                if score > best_score:
                    best_member_id = member["id"]
                    best_known_id = known_id
                    best_score = score
            if is_exact:
                break

        qualified = is_exact or best_score >= MATCH_THRESHOLD
        scored.append({
            **player,
            "member_id": best_member_id,
            "matched_game_id": best_known_id,
            "match_score": best_score,
            "matched": qualified,
        })

    # 排序：已匹配优先，精确匹配优先于模糊，然后按分数降序
    scored.sort(key=lambda p: (
        p["matched"],
        1 if p.get("match_score", 0) >= 1.0 else 0,  # 精确匹配优先
        p["match_score"],
    ), reverse=True)

    # 去重取前 5
    our_team = []
    seen_member_ids = set()
    for p in scored:
        if not p["matched"]:
            continue
        if p["member_id"] in seen_member_ids:
            continue
        our_team.append(p)
        seen_member_ids.add(p["member_id"])
        if len(our_team) >= 5:
            break

    return our_team


def _next_game_sequence(game_date: str) -> int:
    """获取指定日期下一场的流水号（自动递增）。"""
    last = (
        supabase.table("sessions")
        .select("game_sequence")
        .eq("date", game_date)
        .order("game_sequence", desc=True)
        .limit(1)
        .execute()
    )
    return (last.data[0]["game_sequence"] + 1) if last.data else 1


def _validate_ocr_heroes(players: list[dict]) -> None:
    """
    OCR 行偏移纠错：当 hero 字段实际是另一个玩家的 game_id 时，交换回来。

    王者荣耀结算页布局密集，OCR 有时会把相邻行的 hero 和 game_id 配对错位。
    检测方法：如果某个玩家的 hero 不是已知英雄名，而是另一个玩家的 game_id，
    说明发生了行间错位，把错位的 hero 交换回去。
    """
    known = get_known_heroes()

    # 本轮所有 OCR 输出的 game_id
    all_gids = {p.get("game_id", "") for p in players if p.get("game_id")}

    # 检测 1：hero 字段中混入了 game_id（行内错位）
    for _ in range(3):
        swapped = False
        for p in players:
            hero = p.get("hero", "")
            if not hero or hero in known:
                continue
            if hero in all_gids:
                other = next(
                    (o for o in players if o.get("game_id") == hero),
                    None
                )
                if other and other is not p:
                    p["hero"], other["hero"] = other["hero"], p["hero"]
                    swapped = True
                    break
        if not swapped:
            break

    # 检测 2：同一局中英雄名应该全部唯一（王者荣耀不允许重复选英雄）
    # 如果 10 人中出现了重复的英雄，说明行间严重错位
    heroes = [p.get("hero", "") for p in players if p.get("hero")]
    if len(heroes) != len(set(heroes)):
        # 有重复英雄 → 尝试通过 game_id 校正
        from collections import Counter
        dupes = [h for h, c in Counter(heroes).items() if c > 1]
        for dup in dupes:
            # 找出持有这个英雄的多个玩家
            dup_players = [p for p in players if p.get("hero") == dup]
            for p in dup_players:
                # 如果这个玩家的 game_id 是另一个已知成员，尝试交换
                pass  # 复杂情况暂不自动修复，靠 prompt 改善


def _parse_score(val) -> float:
    """安全解析评分，支持各种 OCR 输出格式（"12.5"、"12.5分"、None 等）。"""
    if val is None:
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    # 字符串：去除非数字字符（保留 . 和 -）
    cleaned = "".join(c for c in str(val) if c.isdigit() or c in ".-")
    try:
        return float(cleaned) if cleaned else 0.0
    except ValueError:
        return 0.0


def _mark_mvp_inplace(players: list[dict]) -> None:
    """在 players 列表中将评分最高的设为 MVP（预览阶段使用，不写 DB）。

    优先用 score 判断；如果 OCR 没读到 score（全为 0），降级用 KDA 判断。
    """
    our = [p for p in players if p.get("matched")]
    if not our:
        return
    for p in players:
        p["mvp"] = False

    # 方案 1：按 score
    scores = [_parse_score(p.get("score")) for p in our]
    if max(scores) > 0:
        top = max(our, key=lambda p: _parse_score(p.get("score")))
        top["mvp"] = True
        return

    # 方案 2：KDA 兜底（score 全为 0 时）
    def _kda_score(p):
        return (int(p.get("kills", 0) or 0) * 10
              + int(p.get("assists", 0) or 0) * 5
              - int(p.get("deaths", 0) or 0) * 3)
    kda_scores = [_kda_score(p) for p in our]
    if max(kda_scores) > 0:
        top = max(our, key=_kda_score)
        top["mvp"] = True


def _compute_mvp(players: list[dict]) -> None:
    """在同一局中，我方队伍里 score 最高的玩家设为 MVP。
    MVP 是唯一的：最高分平局时只给第一个。
    """
    our_members = [p for p in players if p.get("member_id")]
    if not our_members:
        return

    # 按 score 降序（安全解析）
    our_members.sort(key=lambda p: _parse_score(p.get("score")), reverse=True)
    top_score = _parse_score(our_members[0].get("score"))

    # 只有 score > 0 才设 MVP（避免 OCR 全 0 时错误标记）
    if top_score > 0:
        top_member_id = our_members[0]["member_id"]
        supabase.table("player_stats").update({"mvp": True}).eq(
            "session_id", our_members[0].get("_session_id")
        ).eq("member_id", top_member_id).execute()

        # 同局其他人设为非 MVP
        for p in our_members[1:]:
            if p.get("member_id") and p["member_id"] != top_member_id:
                supabase.table("player_stats").update({"mvp": False}).eq(
                    "session_id", our_members[0].get("_session_id")
                ).eq("member_id", p["member_id"]).execute()


def _build_player_rows(players: list[dict], session_id: int, members: list[dict]) -> tuple[list[dict], list[str]]:
    """构建 player_stats 插入行。返回 (to_insert, unmatched_ids)。"""
    to_insert = []
    unmatched = []
    for player in players:
        member_id = player.get("member_id")
        if not member_id:
            member_id, _ = find_member_id(player["game_id"], members)
        if member_id:
            to_insert.append({
                "session_id":    session_id,
                "member_id":     member_id,
                "hero":          player.get("hero", ""),
                "game_id":       player.get("matched_game_id") or player.get("game_id", ""),
                "position":      player.get("position"),
                "mvp":           False,  # 先全 false，_compute_mvp 再更新
                "rating":        player.get("rating"),
                "score":         player.get("score", 0),
                "kills":         player.get("kills", 0),
                "deaths":        player.get("deaths", 0),
                "assists":       player.get("assists", 0),
                "damage":        player.get("damage", 0),
                "damage_taken":  player.get("damage_taken", 0),
                "healing":       player.get("healing", 0),
                "gold":          player.get("gold", 0),
            })
        else:
            unmatched.append(player["game_id"])

    # 附上 session_id 供后续 _compute_mvp 使用
    for p in to_insert:
        p["_session_id"] = session_id

    return to_insert, unmatched


# ── 旧端点（单张上传）──────────────────────────────────────────────────────────

@router.post("/extract")
async def extract_screenshots(
    kda_image: UploadFile = File(...),
    damage_image: UploadFile = File(...),
    _: bool = Depends(verify_password),
):
    """上传两张截图，VL 识别后自动判断我方队伍（不写入数据库）。"""
    kda_bytes = await kda_image.read()
    damage_bytes = await damage_image.read()

    data = await extract_game_data(kda_bytes, damage_bytes)

    _validate_ocr_heroes(data.get("players", []))
    our_team = match_our_team(data.get("players", []))

    heroes = [p.get("hero", "") for p in our_team]
    position_map = infer_positions([h for h in heroes if h])
    for player in our_team:
        player["position"] = position_map.get(player.get("hero", ""))

    _mark_mvp_inplace(our_team)

    return {"result": data["result"], "players": our_team}


@router.post("/save")
async def save_game(
    game_date: str = Form(...),
    game_data: str = Form(...),
    _: bool = Depends(verify_password),
):
    """保存单局数据（game_sequence 自动分配）。"""
    data = json.loads(game_data)
    seq = _next_game_sequence(game_date)

    # 写入场次
    session_result = (
        supabase.table("sessions")
        .insert({"date": game_date, "game_sequence": seq, "result": data["result"]})
        .execute()
    )
    session_id = session_result.data[0]["id"]

    members = get_all_members()
    to_insert, unmatched = _build_player_rows(data.get("players", []), session_id, members)

    if to_insert:
        supabase.table("player_stats").insert([{k: v for k, v in p.items() if k != "_session_id"} for p in to_insert]).execute()

    # 计算 MVP（从 score 确定）
    _compute_mvp(to_insert)

    return {
        "success": True,
        "session_id": session_id,
        "game_sequence": seq,
        "saved_count": len(to_insert),
        "unmatched_ids": unmatched,
    }


# ── 批量上传 ──────────────────────────────────────────────────────────────────

def _fingerprint_overlap(a: dict, b: dict) -> int:
    set_a = set(a.get("heroes", [])) | set(a.get("game_ids", []))
    set_b = set(b.get("heroes", [])) | set(b.get("game_ids", []))
    return len(set_a & set_b)


def _match_pairs(kda_scans: list[dict], dmg_scans: list[dict]) -> list[tuple[dict, Optional[dict]]]:
    """贪心配对同场比赛的两张截图。"""
    def best_overlap(kda):
        if not dmg_scans:
            return 0
        return max(_fingerprint_overlap(kda, d) for d in dmg_scans)

    kda_sorted = sorted(kda_scans, key=best_overlap, reverse=True)
    used = set()
    result = []

    for kda in kda_sorted:
        best_score, best_dmg = -1, None
        for i, dmg in enumerate(dmg_scans):
            if i in used:
                continue
            score = _fingerprint_overlap(kda, dmg)
            if score > best_score:
                best_score, best_dmg = score, (i, dmg)
        if best_dmg is not None:
            result.append((kda, best_dmg[1], best_score))
            used.add(best_dmg[0])
        else:
            result.append((kda, None, 0))

    return result


async def _process_one_pair(kda: dict, dmg: dict, members: list[dict]) -> dict:
    data = await extract_game_data(kda["bytes"], dmg["bytes"])

    # 纠偏：OCR 行错位导致 hero-game_id 配对错误（要在匹配前做）
    _validate_ocr_heroes(data.get("players", []))

    our_team = match_our_team(data.get("players", []), members)
    heroes = [p.get("hero", "") for p in our_team]
    position_map = infer_positions([h for h in heroes if h])
    for player in our_team:
        player["position"] = position_map.get(player.get("hero", ""))

    # MVP = 我方评分最高者（预览阶段也计算，不依赖 OCR）
    _mark_mvp_inplace(our_team)

    return {"result": data["result"], "players": our_team}


@router.post("/batch")
async def batch_extract(
    images: List[UploadFile] = File(...),
    _: bool = Depends(verify_password),
):
    """批量上传：扫描 → 配对 → 提取 → 识别成员 + 位置推断。"""
    async def read_and_scan(img: UploadFile) -> dict:
        raw = await img.read()
        scan = await scan_screenshot(raw)
        return {
            "filename": img.filename,
            "type":     scan.get("type", "unknown"),
            "heroes":   scan.get("heroes", []),
            "game_ids": scan.get("game_ids", []),
            "bytes":    raw,
        }

    scans = await asyncio.gather(*[read_and_scan(img) for img in images])

    kda_scans = [s for s in scans if s["type"] == "kda"]
    dmg_scans = [s for s in scans if s["type"] == "damage"]
    unknown   = [s for s in scans if s["type"] == "unknown"]

    pairs = _match_pairs(kda_scans, dmg_scans)
    members = get_all_members()

    matched_pairs   = [(k, d, score) for k, d, score in pairs if d is not None]
    unmatched_kdas  = [k for k, d, _ in pairs if d is None]

    async def extract_pair(kda, dmg, score, idx):
        try:
            game_data = await _process_one_pair(kda, dmg, members)
            return {
                "status":       "ok",
                "pair_index":   idx,
                "match_score":  score,
                "kda_filename": kda["filename"],
                "dmg_filename": dmg["filename"],
                **game_data,
            }
        except Exception as e:
            return {
                "status":       "error",
                "pair_index":   idx,
                "kda_filename": kda["filename"],
                "dmg_filename": dmg["filename"],
                "error":        str(e),
            }

    games = await asyncio.gather(*[
        extract_pair(k, d, score, i)
        for i, (k, d, score) in enumerate(matched_pairs)
    ])

    # 未配对的图
    used_dmg_indices = {dmg_scans.index(d) for _, d, _ in matched_pairs if d is not None}
    unmatched_list = (
        [{"filename": k["filename"], "reason": "无匹配数据页"} for k in unmatched_kdas]
        + [{"filename": dmg_scans[i]["filename"], "reason": "无匹配KDA页"}
           for i in range(len(dmg_scans)) if i not in used_dmg_indices]
        + [{"filename": s["filename"], "reason": "无法识别截图类型"} for s in unknown]
    )

    return {
        "games":     list(games),
        "unmatched": unmatched_list,
        "stats": {
            "total_images":  len(scans),
            "kda_count":     len(kda_scans),
            "damage_count":  len(dmg_scans),
            "matched_pairs": len(matched_pairs),
        },
    }


@router.post("/batch_save")
async def batch_save(
    games_data: str = Form(...),
    _: bool = Depends(verify_password),
):
    """批量保存已确认的场次数据。game_sequence 自动分配。"""
    games = json.loads(games_data)
    results = []
    members = get_all_members()

    for game in games:
        game_date = game["game_date"]
        data = game  # result + players 同级

        seq = _next_game_sequence(game_date)

        try:
            session_result = (
                supabase.table("sessions")
                .insert({"date": game_date, "game_sequence": seq, "result": data["result"]})
                .execute()
            )
            session_id = session_result.data[0]["id"]

            to_insert, unmatched = _build_player_rows(data.get("players", []), session_id, members)
            if to_insert:
                supabase.table("player_stats").insert(
                    [{k: v for k, v in p.items() if k != "_session_id"} for p in to_insert]
                ).execute()

            _compute_mvp(to_insert)

            results.append({
                "game_date":    game_date,
                "sequence":     seq,
                "status":       "saved",
                "session_id":   session_id,
                "saved_count":  len(to_insert),
                "unmatched_ids": unmatched,
            })
        except Exception as e:
            results.append({
                "game_date": game_date,
                "status": "error", "reason": str(e),
            })

    saved = sum(1 for r in results if r["status"] == "saved")
    return {"results": results, "saved": saved, "total": len(games)}


# ── 数据管理端点（编辑/删除）─────────────────────────────────────────────────

@router.delete("/session/{session_id}")
async def delete_session(session_id: int, _: bool = Depends(verify_password)):
    """删除一局（连带 player_stats 级联删除）。"""
    supabase.table("player_stats").delete().eq("session_id", session_id).execute()
    supabase.table("sessions").delete().eq("id", session_id).execute()
    return {"success": True, "session_id": session_id}


@router.get("/sessions")
async def list_sessions(limit: int = 50, offset: int = 0):
    """列出场次，含每局每人数据（用于数据管理页面）。"""
    sessions = (
        supabase.table("sessions")
        .select("*, player_stats(*, members(name, color, game_ids))")
        .order("date", desc=True)
        .order("game_sequence", desc=True)
        .range(offset, offset + limit - 1)
        .execute()
    )
    return sessions.data


@router.put("/player_stat/{stat_id}")
async def update_player_stat(
    stat_id: int,
    updates: dict = None,
    _: bool = Depends(verify_password),
):
    """更新单个 player_stat 字段（如修正英雄名、KDA 等）。"""
    if not updates:
        raise HTTPException(status_code=400, detail="没有要更新的字段")

    allowed = {"hero", "kills", "deaths", "assists", "damage", "damage_taken",
               "healing", "gold", "position", "rating", "score", "game_id"}
    clean = {k: v for k, v in updates.items() if k in allowed}

    if not clean:
        raise HTTPException(status_code=400, detail="没有可更新的字段")

    supabase.table("player_stats").update(clean).eq("id", stat_id).execute()
    return {"success": True, "id": stat_id, "updated": clean}
