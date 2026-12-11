"""ilab_ssh.py - laptop side of the SSH tunnel (Person A).

connect_ilab()   opens an SSH connection to iLab with paramiko.
run_ilab_query() runs ilab_script.py on iLab with one SQL query and
                 returns what it printed (a table, or a line starting "ERROR:").
"""
import shlex

import paramiko

ILAB_HOST = "ilab.cs.rutgers.edu"
# venv python on iLab (has pandas + psycopg2) and the script path
REMOTE_CMD = "~/cs336/venv/bin/python ~/cs336/ilab_script.py"


def connect_ilab(username: str, password: str) -> paramiko.SSHClient:
    """Log in to iLab. The password comes from the caller (getpass) and is never printed."""
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        client.connect(ILAB_HOST, username=username, password=password,
                       look_for_keys=False, allow_agent=False, timeout=15)
    except paramiko.AuthenticationException:
        # iLab sometimes only offers "keyboard-interactive" login (the
        # "Password:" prompt). Answer every prompt it sends with the password.
        client.close()
        transport = paramiko.Transport((ILAB_HOST, 22))
        transport.connect()
        transport.auth_interactive(username, lambda title, instr, prompts: [password] * len(prompts))
        client = paramiko.SSHClient()
        client._transport = transport
    return client


def run_ilab_query(client, sql: str) -> str:
    """Run one SELECT on iLab. Returns the printed table, or a string starting with 'ERROR:'."""
    command = REMOTE_CMD + " " + shlex.quote(sql)   # shlex.quote keeps the SQL as ONE argument
    try:
        _, stdout, stderr = client.exec_command(command, timeout=60)
        out = stdout.read().decode("utf-8", errors="replace").rstrip()
        err = stderr.read().decode("utf-8", errors="replace").strip()
    except Exception as e:                            # lost connection, timeout, ...
        return f"ERROR: SSH problem: {e}"
    if out:
        return out
    return "ERROR: " + (err or "no output from ilab_script.py")
