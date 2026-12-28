# -*- coding: utf-8 -*-
"""
Antigravity Migrator - SQLite & Konuşma Eşleştirme Yardımcıları
- WAL uyumlu SQLite yedekleme (backup_sqlite_db)
- Proje klasörleri ile konuşma geçmişini eşleştirme (scan_conversations_metadata)
- Seçilen tekil konuşmalara göre filtrelenmiş conversation_summaries.db üretme
- İçe aktarmada kayıpsız SQLite birleştirme (merge_conversation_summaries_db)
"""

import os
import shutil
import sqlite3
import datetime


def backup_sqlite_db(src_db, dst_db):
    os.makedirs(os.path.dirname(dst_db), exist_ok=True)
    if os.path.exists(dst_db):
        try:
            os.remove(dst_db)
        except Exception:
            pass
    try:
        src_conn = sqlite3.connect(f"file:{src_db}?mode=ro", uri=True, timeout=10.0)
        dst_conn = sqlite3.connect(dst_db, timeout=10.0)
        with dst_conn:
            src_conn.backup(dst_conn)
        dst_conn.close()
        src_conn.close()
    except Exception:
        shutil.copy2(src_db, dst_db)


def parse_iso_timestamp(iso_str):
    if not iso_str:
        return 0.0
    try:
        # '2026-12-22 11:30:54.6831428+00:00' gibi formatları temizle
        clean = iso_str.strip().replace("Z", "+00:00")
        if "." in clean:
            head, tail = clean.split(".", 1)
            tz = ""
            for sep in ("+", "-"):
                if sep in tail:
                    frac, tz_part = tail.split(sep, 1)
                    tz = sep + tz_part
                    tail = frac
                    break
            tail = tail[:6].ljust(6, "0")
            clean = f"{head}.{tail}{tz}"
        dt = datetime.datetime.fromisoformat(clean)
        return dt.timestamp()
    except Exception:
        return 0.0


def scan_conversations_metadata(agy_root, project_names):
    """
    conversation_summaries.db ve conversations/*.db dosyalarını tarar;
    her konuşmanın başlığını, boyutunu, son güncellenme tarihini ve
    ilişkili olduğu proje klasörlerini tespit eder.
    Dönüş: (conversations_list, project_to_convs_dict)
    """
    conv_dir = os.path.join(agy_root, "conversations")
    summaries_db = os.path.join(agy_root, "conversation_summaries.db")
    conversations = []
    project_to_convs = {p: [] for p in project_names}

    if not os.path.exists(summaries_db) and not os.path.exists(conv_dir):
        return conversations, project_to_convs

    summaries_map = {}
    fts_titles = {}
    matched_proj_by_cid = {}

    if os.path.exists(summaries_db):
        try:
            conn = sqlite3.connect(f"file:{summaries_db}?mode=ro", uri=True, timeout=5.0)
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}

            if "conversation_summaries" in tables:
                rows = conn.execute(
                    "SELECT conversation_id, title, preview, workspace_uris, last_modified_time "
                    "FROM conversation_summaries"
                ).fetchall()
                for cid, title, preview, ws_uris, lmt in rows:
                    summaries_map[cid] = {
                        "title": (title or "").strip(),
                        "preview": (preview or "").strip(),
                        "workspace_uris": (ws_uris or "").strip(),
                        "last_modified": parse_iso_timestamp(lmt)
                    }

            if "conversations_fts" in tables:
                for cid, ftitle in conn.execute(
                    "SELECT DISTINCT conversation_id, title FROM conversations_fts WHERE title != ''"
                ).fetchall():
                    if cid not in fts_titles:
                        fts_titles[cid] = ftitle.strip()

                # Proje <-> Konuşma Eşleştirme
                for proj in project_names:
                    if len(proj) < 3:
                        continue
                    like_pat = f"%{proj}%"
                    cids = [
                        r[0] for r in conn.execute(
                            "SELECT DISTINCT conversation_id FROM conversations_fts "
                            "WHERE user_body LIKE ? OR agent_body LIKE ? OR title LIKE ? OR workspace LIKE ? OR project LIKE ?",
                            (like_pat, like_pat, like_pat, like_pat, like_pat)
                        ).fetchall()
                    ]
                    for cid in cids:
                        matched_proj_by_cid.setdefault(cid, set()).add(proj)

            # workspace_uris eşleştirmesi
            for cid, info in summaries_map.items():
                ws = info["workspace_uris"].lower()
                if ws:
                    for proj in project_names:
                        if len(proj) >= 3 and proj.lower() in ws:
                            matched_proj_by_cid.setdefault(cid, set()).add(proj)

            conn.close()
        except Exception:
            pass

    # conversations/*.db dosyalarını tara
    db_files = {}
    if os.path.exists(conv_dir):
        for fn in os.listdir(conv_dir):
            if fn.lower().endswith(".db"):
                cid = fn[:-3]
                fp = os.path.join(conv_dir, fn)
                try:
                    db_files[cid] = (fp, os.path.getsize(fp), os.path.getmtime(fp))
                except Exception:
                    pass

    all_cids = set(summaries_map.keys()) | set(db_files.keys())
    for cid in all_cids:
        s_info = summaries_map.get(cid, {})
        db_info = db_files.get(cid)
        title = s_info.get("title") or fts_titles.get(cid) or s_info.get("preview") or ""
        if not title:
            title = f"Adsız Konuşma ({cid[:8]})"
        # Çok uzun başlıkları kırp
        if len(title) > 75:
            title = title[:72] + "..."

        sz = db_info[1] if db_info else 0
        mtime = max(s_info.get("last_modified", 0.0), db_info[2] if db_info else 0.0)
        matched_projs = sorted(matched_proj_by_cid.get(cid, []))

        for p in matched_projs:
            project_to_convs.setdefault(p, []).append((cid, title))

        conversations.append({
            "conversation_id": cid,
            "title": title,
            "size": sz,
            "last_modified": mtime,
            "db_path": db_info[0] if db_info else "",
            "matched_projects": matched_projs
        })

    conversations.sort(key=lambda x: x["last_modified"], reverse=True)
    return conversations, project_to_convs


def export_filtered_conversations_db(src_summaries_db, dst_summaries_db, selected_conv_ids):
    """
    Yalnızca seçilen conversation_id'leri içeren temiz bir conversation_summaries.db üretir.
    """
    if not os.path.exists(src_summaries_db):
        return

    backup_sqlite_db(src_summaries_db, dst_summaries_db)
    if not selected_conv_ids:
        return

    conn = sqlite3.connect(dst_summaries_db, timeout=15.0)
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        sel_set = set(selected_conv_ids)

        # Tüm mevcut ID'leri al ve seçili olmayanları sil
        if "conversation_summaries" in tables:
            all_ids = [r[0] for r in conn.execute("SELECT conversation_id FROM conversation_summaries").fetchall()]
            to_del = [(cid,) for cid in all_ids if cid not in sel_set]
            if to_del:
                conn.executemany("DELETE FROM conversation_summaries WHERE conversation_id = ?", to_del)

        if "conversation_parents" in tables:
            all_pids = [r[0] for r in conn.execute("SELECT conversation_id FROM conversation_parents").fetchall()]
            to_del_p = [(cid,) for cid in all_pids if cid not in sel_set]
            if to_del_p:
                conn.executemany("DELETE FROM conversation_parents WHERE conversation_id = ?", to_del_p)

        if "conversations_fts" in tables:
            all_fids = [r[0] for r in conn.execute("SELECT DISTINCT conversation_id FROM conversations_fts").fetchall()]
            to_del_f = [(cid,) for cid in all_fids if cid not in sel_set]
            if to_del_f:
                conn.executemany("DELETE FROM conversations_fts WHERE conversation_id = ?", to_del_f)

        conn.commit()
        try:
            conn.execute("VACUUM")
        except Exception:
            pass
    finally:
        conn.close()


def merge_conversation_summaries_db(src_db, dst_db):
    if not os.path.exists(src_db):
        return (0, 0)

    os.makedirs(os.path.dirname(dst_db), exist_ok=True)

    if not os.path.exists(dst_db):
        backup_sqlite_db(src_db, dst_db)
        try:
            conn = sqlite3.connect(dst_db, timeout=10.0)
            total = conn.execute("SELECT COUNT(*) FROM conversation_summaries").fetchone()[0]
            conn.close()
            return (total, total)
        except Exception:
            return (0, 0)

    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    bak_path = f"{dst_db}.bak_{ts}"
    backup_sqlite_db(dst_db, bak_path)

    conn = sqlite3.connect(dst_db, timeout=15.0)
    try:
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except Exception:
            pass

        conn.execute("ATTACH DATABASE ? AS src_db", (src_db,))

        dst_cols = [r[1] for r in conn.execute("PRAGMA main.table_info(conversation_summaries)").fetchall()]
        src_cols = [r[1] for r in conn.execute("PRAGMA src_db.table_info(conversation_summaries)").fetchall()]
        common_cols = [c for c in dst_cols if c in src_cols]

        added_count = 0
        if common_cols:
            cols_sql = ", ".join(f'"{c}"' for c in common_cols)
            cur = conn.execute(
                f"INSERT OR IGNORE INTO main.conversation_summaries ({cols_sql}) "
                f"SELECT {cols_sql} FROM src_db.conversation_summaries"
            )
            added_count = cur.rowcount if cur.rowcount is not None and cur.rowcount >= 0 else 0

        dst_tables = {r[0] for r in conn.execute("SELECT name FROM main.sqlite_master WHERE type='table'").fetchall()}
        src_tables = {r[0] for r in conn.execute("SELECT name FROM src_db.sqlite_master WHERE type='table'").fetchall()}

        if "conversation_parents" in dst_tables and "conversation_parents" in src_tables:
            conn.execute(
                "INSERT OR IGNORE INTO main.conversation_parents (conversation_id, parent_id) "
                "SELECT conversation_id, parent_id FROM src_db.conversation_parents"
            )

        if "conversations_fts" in dst_tables and "conversations_fts" in src_tables:
            dst_fts_cols = [r[1] for r in conn.execute("PRAGMA main.table_info(conversations_fts)").fetchall()]
            src_fts_cols = [r[1] for r in conn.execute("PRAGMA src_db.table_info(conversations_fts)").fetchall()]
            common_fts_cols = [c for c in dst_fts_cols if c in src_fts_cols]
            if common_fts_cols:
                fts_sql = ", ".join(f'"{c}"' for c in common_fts_cols)
                conn.execute(
                    f"INSERT INTO main.conversations_fts ({fts_sql}) "
                    f"SELECT {fts_sql} FROM src_db.conversations_fts "
                    f"WHERE conversation_id NOT IN (SELECT DISTINCT conversation_id FROM main.conversations_fts)"
                )

        conn.commit()
        conn.execute("DETACH DATABASE src_db")

        total_count = conn.execute("SELECT COUNT(*) FROM main.conversation_summaries").fetchone()[0]
        return (added_count, total_count)
    finally:
        conn.close()
