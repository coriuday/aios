#!/usr/bin/env bash
# ══════════════════════════════════════════════════════════════════════════════
#  AIOS Memory CLI — manage and inspect all memory systems
# ══════════════════════════════════════════════════════════════════════════════

AIOS_DIR="${AIOS_DIR:-$HOME/.aios}"
C_CYAN='\033[0;36m'; C_GREEN='\033[0;32m'; C_YELLOW='\033[1;33m'
C_BOLD='\033[1m'; C_DIM='\033[2m'; C_RESET='\033[0m'

_python() { python3 "$@"; }

cmd_memory_profile() {
  echo -e "\n${C_BOLD}${C_CYAN}Owner Profile${C_RESET}"
  _python << 'PYEOF'
import sys, json
from pathlib import Path
import os

AIOS_DIR  = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))
PROFILE_F = AIOS_DIR / "memory" / "owner" / "profile.json"

if not PROFILE_F.exists():
    print("  No profile yet — start using AIOS to build it.")
    sys.exit(0)

p = json.loads(PROFILE_F.read_text())

def show(label, value, color="\033[0;36m"):
    if value:
        print(f"  {color}{label:20}\033[0m {value}")

ident = p.get("identity", {})
work  = p.get("work", {})
sched = p.get("schedule", {})
prefs = p.get("preferences", {})
goals = p.get("goals", {})
skills= p.get("skills", {})
meta  = p.get("meta", {})

print(f"\n  \033[1mIdentity\033[0m")
show("Name",        ident.get("name", "Unknown"))
show("Timezone",    ident.get("timezone"))
show("Location",    ident.get("location"))

print(f"\n  \033[1mWork\033[0m")
show("Role",        work.get("role"))
show("Languages",   ", ".join(work.get("languages", [])[:8]))
show("Tools",       ", ".join(work.get("tools", [])[:8]))
show("Projects",    ", ".join(work.get("current_projects", [])[:3]))

print(f"\n  \033[1mSchedule\033[0m")
show("Work hours",  f"{sched.get('work_start_hour',9)}:00 – {sched.get('work_end_hour',18)}:00")

print(f"\n  \033[1mPreferences\033[0m")
show("Notifications", prefs.get("notification_verbosity"))
show("AI proactivity",prefs.get("ai_proactivity"))
show("Response depth",prefs.get("explanation_depth"))
show("Editor",      prefs.get("editor"))

print(f"\n  \033[1mSkills\033[0m")
show("Strong in",   ", ".join(skills.get("strong",  [])[:5]))
show("Learning",    ", ".join(skills.get("learning",[])[:5]))

print(f"\n  \033[1mGoals\033[0m")
for g in goals.get("short_term", [])[:5]:
    print(f"    • {g}")

print(f"\n  \033[1mMeta\033[0m")
show("Interactions",  str(meta.get("total_interactions", 0)))
show("Profile conf.", f"{meta.get('confidence_score', 0):.0%}")
show("Last updated",  meta.get("last_updated", "")[:16])
print()
PYEOF
}

cmd_memory_stats() {
  echo -e "\n${C_BOLD}Memory Statistics${C_RESET}"
  _python << 'PYEOF'
import os, json
from pathlib import Path

AIOS_DIR  = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))

# Episodic
episodic_db = AIOS_DIR / "memory" / "episodic.db"
if episodic_db.exists():
    import sqlite3
    conn = sqlite3.connect(episodic_db)
    total   = conn.execute("SELECT COUNT(*) FROM episodes").fetchone()[0]
    flagged = conn.execute("SELECT COUNT(*) FROM episodes WHERE flagged=1").fetchone()[0]
    problems= conn.execute("SELECT COUNT(*) FROM problem_solutions WHERE success=1").fetchone()[0]
    by_type = conn.execute("SELECT episode_type, COUNT(*) n FROM episodes GROUP BY episode_type").fetchall()
    conn.close()
    print(f"\n  \033[1mEpisodic Memory\033[0m")
    print(f"    Total episodes:   {total}")
    print(f"    Flagged important:{flagged}")
    print(f"    Problems solved:  {problems}")
    for row in by_type:
        print(f"    {row[0]:20} {row[1]}")
else:
    print("  Episodic: not initialized yet")

# Semantic
semantic_db = AIOS_DIR / "memory" / "semantic.db"
if semantic_db.exists():
    import sqlite3
    conn = sqlite3.connect(semantic_db)
    total  = conn.execute("SELECT COUNT(*) FROM knowledge").fetchone()[0]
    by_type= conn.execute("SELECT chunk_type, COUNT(*) n FROM knowledge GROUP BY chunk_type").fetchall()
    conn.close()
    print(f"\n  \033[1mSemantic Memory\033[0m")
    print(f"    Total chunks: {total}")
    for row in by_type:
        print(f"    {row[0]:20} {row[1]}")
else:
    print("  Semantic: not initialized yet")

# Facts
facts_file = AIOS_DIR / "memory" / "owner" / "facts.jsonl"
if facts_file.exists():
    facts = [l for l in facts_file.read_text().split("\n") if l.strip()]
    print(f"\n  \033[1mOwner Facts\033[0m")
    print(f"    Recorded facts: {len(facts)}")
print()
PYEOF
}

cmd_memory_search() {
  local query="${*}"
  [[ -z "$query" ]] && { read -rp "Search query: " query; }
  echo -e "\n${C_BOLD}Memory Search:${C_RESET} $query"
  _python << PYEOF
import os, sqlite3, json
from pathlib import Path

AIOS_DIR = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))
query    = """$query"""

# Search episodic
edb = AIOS_DIR / "memory" / "episodic.db"
if edb.exists():
    conn = sqlite3.connect(edb)
    rows = conn.execute(
        "SELECT title, timestamp, episode_type FROM episodes "
        "WHERE title LIKE ? OR content LIKE ? ORDER BY timestamp DESC LIMIT 5",
        (f"%{query}%", f"%{query}%")
    ).fetchall()
    conn.close()
    if rows:
        print(f"\n  \033[1mEpisodic matches:\033[0m")
        for r in rows:
            print(f"    [{r[2]:15}] {r[1][:10]}  {r[0]}")

# Search semantic
sdb = AIOS_DIR / "memory" / "semantic.db"
if sdb.exists():
    conn = sqlite3.connect(sdb)
    rows = conn.execute(
        "SELECT content, chunk_type, importance FROM knowledge "
        "WHERE content LIKE ? OR summary LIKE ? ORDER BY importance DESC LIMIT 5",
        (f"%{query}%", f"%{query}%")
    ).fetchall()
    conn.close()
    if rows:
        print(f"\n  \033[1mSemantic matches:\033[0m")
        for r in rows:
            print(f"    [{r[1]:15}] {r[0][:100]}")
print()
PYEOF
}

cmd_memory_remember() {
  local content="${*}"
  [[ -z "$content" ]] && { read -rp "What should I remember? " content; }

  _python << PYEOF
import os, sqlite3, json
from pathlib import Path
from datetime import datetime

AIOS_DIR = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))
content  = """$content"""

# Store in semantic
sdb = AIOS_DIR / "memory" / "semantic.db"
sdb.parent.mkdir(parents=True, exist_ok=True)
conn = sqlite3.connect(sdb)
conn.execute("CREATE TABLE IF NOT EXISTS knowledge (id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT, content TEXT, summary TEXT DEFAULT '', source TEXT, chunk_type TEXT, tags TEXT, importance REAL, access_count INTEGER DEFAULT 0, last_accessed TEXT DEFAULT '')")
conn.execute(
    "INSERT INTO knowledge (timestamp, content, source, chunk_type, importance, tags) VALUES (?,?,?,?,?,?)",
    (datetime.now().isoformat(), content, "user_explicit", "user_note", 0.95, '["remember","explicit"]')
)
conn.commit()
conn.close()
print(f"\033[0;32m✓\033[0m Remembered: {content[:60]}")
PYEOF
}

cmd_memory_forget() {
  local query="${*}"
  [[ -z "$query" ]] && { read -rp "What to soft-forget? " query; }
  echo -e "${C_YELLOW}Soft-forgetting:${C_RESET} $query"
  _python << PYEOF
import os, sqlite3
from pathlib import Path
AIOS_DIR = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))
sdb = AIOS_DIR / "memory" / "semantic.db"
if sdb.exists():
    conn = sqlite3.connect(sdb)
    result = conn.execute(
        "UPDATE knowledge SET importance=0.01 WHERE content LIKE ?",
        (f"%$query%",)
    )
    conn.commit()
    count = result.rowcount
    conn.close()
    print(f"\033[0;32m✓\033[0m Soft-forgot {count} memory chunks matching: $query")
else:
    print("No semantic memory database found")
PYEOF
}

cmd_memory_help() {
  cat << EOF

${C_BOLD}${C_CYAN}AIOS Memory Commands${C_RESET}

  ${C_CYAN}aios memory profile${C_RESET}          Show what AIOS knows about you
  ${C_CYAN}aios memory stats${C_RESET}             Memory system statistics
  ${C_CYAN}aios memory search <query>${C_RESET}    Search all memories
  ${C_CYAN}aios memory remember <text>${C_RESET}   Explicitly tell AIOS to remember something
  ${C_CYAN}aios memory forget <query>${C_RESET}    Soft-forget memories matching a query

${C_BOLD}Examples:${C_RESET}
  aios memory profile
  aios memory remember "my AWS account is for the startup project"
  aios memory search "docker error last week"
  aios memory forget "old project XYZ"

${C_BOLD}How memory grows:${C_RESET}
  • Every conversation → stored in episodic memory
  • Every fact learned → stored in owner profile
  • Every problem solved → stored for future reference
  • Nightly: LLM consolidates patterns into insights
  • Over time: AIOS knows your tools, goals, schedule, preferences

EOF
}

memory_main() {
  local subcmd="${1:-profile}"
  shift || true
  case "$subcmd" in
    profile)  cmd_memory_profile ;;
    stats)    cmd_memory_stats ;;
    search)   cmd_memory_search "$@" ;;
    remember) cmd_memory_remember "$@" ;;
    forget)   cmd_memory_forget "$@" ;;
    help|--help) cmd_memory_help ;;
    *)
      echo -e "${C_YELLOW}!${C_RESET} Unknown memory command: $subcmd"
      cmd_memory_help ;;
  esac
}

if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
  memory_main "$@"
fi
