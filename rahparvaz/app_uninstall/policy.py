"""The names that stay on a bench, the confirmation text, and what a result is called. Nothing here reads anything."""

CORE_APPS = frozenset({"frappe", "erpnext", "hrms"})

# What ``bench init`` and the first build make. Everything else in these three places is deleted.
KEPT_IN_BENCH = frozenset({"apps", "config", "env", "logs", "sites", "Procfile", "patches.txt"})
KEPT_IN_SITES = frozenset({"apps.txt", "apps.json", "assets", "common_site_config.json"})
KEPT_IN_ASSETS = frozenset({"assets.json", "assets-rtl.json", "css", "js", "locale"})

# The keys of ``common_site_config.json`` that make the bench run, not a site. The others are deleted.
KEPT_SETTINGS = frozenset(
	{
		*("background_workers", "file_watcher_port", "frappe_user", "gunicorn_workers", "live_reload"),
		*(
			"rebase_on_pull",
			"restart_supervisor_on_update",
			"restart_systemd_on_update",
			"serve_default_site",
		),
		*(
			"shallow_clone",
			"socketio_port",
			"socketio_backend",
			"webserver_port",
			"workers",
			"developer_mode",
		),
		*("redis_cache", "redis_queue", "redis_socketio", "use_redis_auth", "use_rq_auth", "cache_maxmemory"),
		*("db_type", "db_host", "db_port", "db_socket", "db_ssl_ca", "db_ssl_cert", "db_ssl_key", "rds_db"),
		*(
			"db_ssl_check_hostname",
			"root_login",
			"root_password",
			"mariadb_root_login",
			"mariadb_root_password",
		),
		*("dns_multitenant", "http_timeout", "allow_rate_limiting", "strict_nginx", "supervisor_restart_cmd"),
	}
)

# A file in an app's directory from the moment its deletion begins: see ``cleaning.Bench._delete_folder``.
BEING_DELETED = ".being-deleted"

STARTING, RUNNING = "Starting", "Running"
ACTIVE = (STARTING, RUNNING)
SUCCESS, PARTIAL, FAILED, CANCELLED = "Success", "Partial", "Failed", "Cancelled"


def note(text, *args):
	"""A sentence the screen translates and the report keeps in English."""
	return {"text": text, "args": [str(arg) for arg in args]}


def english(message):
	return message["text"].format(*message["args"]) if message else ""


def confirmation(host):
	"""It names the server: after a move, the old and the new one have the same site name and the same passwords."""
	return f"DELETE EVERYTHING ON {host}"


def final_status(state):
	if state.get("cancelled"):
		return CANCELLED
	if not state.get("failures") and not state.get("remaining"):
		return SUCCESS
	return PARTIAL if state["deleted"] else FAILED
