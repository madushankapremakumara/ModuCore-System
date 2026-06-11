"""
core/network_manager.py — Network node registration, management, and access control.

Flow:
  1. When a request arrives, check_node_access() is called in before_request.
  2. Unknown IPs → auto-registered as 'pending' (blocked from login until approved).
  3. Blocked IPs → get a 403 page immediately, before any auth.
  4. Active nodes → pass through normally.
  5. Super admin / admin can approve, block, or delete nodes from the dashboard.
"""
import socket
import re
from datetime import datetime
from db.database import query, execute
from core.audit import log_action


# ── Helpers ──────────────────────────────────────────────────────────────────

def _is_local_ip(ip: str) -> bool:
    """Return True if the IP is localhost or a private network address."""
    return (
        ip == "127.0.0.1" or
        ip == "::1" or
        ip.startswith("10.") or
        ip.startswith("192.168.") or
        re.match(r"^172\.(1[6-9]|2\d|3[01])\.", ip) is not None
    )


def get_local_ip() -> str:
    """Best-effort: return the server's LAN IP address."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


# ── Node lookup ───────────────────────────────────────────────────────────────

def get_node_by_ip(ip: str):
    return query("SELECT * FROM network_nodes WHERE ip_address = ?", (ip,), one=True)


def get_node_by_id(node_id: int):
    return query("SELECT * FROM network_nodes WHERE id = ?", (node_id,), one=True)


def get_all_nodes(status_filter: str = None) -> list:
    if status_filter:
        return query(
            "SELECT n.*, u.username AS registered_by_name "
            "FROM network_nodes n LEFT JOIN users u ON u.id = n.registered_by "
            "WHERE n.status = ? ORDER BY n.created_at DESC",
            (status_filter,)
        )
    return query(
        "SELECT n.*, u.username AS registered_by_name "
        "FROM network_nodes n LEFT JOIN users u ON u.id = n.registered_by "
        "ORDER BY n.created_at DESC"
    )


def get_node_stats() -> dict:
    rows = query(
        "SELECT status, COUNT(*) AS cnt FROM network_nodes GROUP BY status"
    )
    stats = {"active": 0, "blocked": 0, "pending": 0, "total": 0}
    for r in rows:
        stats[r["status"]] = r["cnt"]
        stats["total"] += r["cnt"]
    return stats


# ── Node registration / update ────────────────────────────────────────────────

def register_node(ip: str, name: str = None, description: str = None,
                  mac: str = None, node_role: str = "client",
                  status: str = "pending", registered_by: int = None) -> int:
    """Insert a new node. Returns new node id."""
    auto_name = name or f"Node-{ip.replace('.', '-')}"
    node_id = execute(
        "INSERT INTO network_nodes "
        "(ip_address, name, mac_address, description, node_role, status, registered_by, last_seen) "
        "VALUES (?,?,?,?,?,?,?,datetime('now'))",
        (ip, auto_name, mac, description, node_role, status, registered_by)
    )
    log_action(
        user_id=registered_by, username=None,
        action="node.register", target=f"node:{node_id}",
        detail=f"Registered {ip} as '{auto_name}' status={status}", ip=ip
    )
    return node_id


def update_node(node_id: int, name: str, description: str,
                node_role: str, mac: str, actor_id: int) -> tuple:
    node = get_node_by_id(node_id)
    if not node:
        return False, "Node not found."
    execute(
        "UPDATE network_nodes SET name=?, description=?, node_role=?, mac_address=? WHERE id=?",
        (name, description, node_role, mac, node_id)
    )
    log_action(user_id=actor_id, username=None,
               action="node.edit", target=f"node:{node_id}",
               detail=f"Updated node '{name}'")
    return True, None


def set_node_status(node_id: int, status: str, actor_id: int) -> tuple:
    """status: active | blocked | pending"""
    node = get_node_by_id(node_id)
    if not node:
        return False, "Node not found."
    execute("UPDATE network_nodes SET status=? WHERE id=?", (status, node_id))
    action_map = {"active": "node.approve", "blocked": "node.block", "pending": "node.pending"}
    log_action(user_id=actor_id, username=None,
               action=action_map.get(status, "node.status_change"),
               target=f"node:{node_id}",
               detail=f"Set status={status} for {node['ip_address']}")
    return True, None


def delete_node(node_id: int, actor_id: int) -> tuple:
    node = get_node_by_id(node_id)
    if not node:
        return False, "Node not found."
    execute("DELETE FROM network_nodes WHERE id=?", (node_id,))
    log_action(user_id=actor_id, username=None,
               action="node.delete", target=f"node:{node_id}",
               detail=f"Deleted node {node['ip_address']}")
    return True, None


def touch_last_seen(ip: str):
    """Update last_seen timestamp for a known node."""
    execute(
        "UPDATE network_nodes SET last_seen=datetime('now') WHERE ip_address=?",
        (ip,)
    )


# ── Access control (called in before_request) ────────────────────────────────

def check_node_access(ip: str, skip_static: bool = True) -> str:
    """
    Returns:
      'allow'   — localhost or active node
      'blocked' — node exists and is blocked
      'pending' — node exists and is pending approval
      'new'     — unknown IP, will be auto-registered as pending
    """
    # Always allow localhost / server itself
    if _is_local_ip(ip) and ip in ("127.0.0.1", "::1"):
        return "allow"

    node = get_node_by_ip(ip)

    if not node:
        # Auto-register as pending
        register_node(ip=ip, status="pending")
        return "new"

    if node["status"] == "active":
        touch_last_seen(ip)
        return "allow"

    if node["status"] == "blocked":
        return "blocked"

    if node["status"] == "pending":
        return "pending"

    return "allow"
