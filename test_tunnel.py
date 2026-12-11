"""test_tunnel.py - checks the SSH tunnel from the laptop to the class database."""
import getpass

from ilab_ssh import connect_ilab, run_ilab_query

username = input("iLab NetID: ").strip()
password = getpass.getpass("iLab password: ")      # typing stays hidden

client = connect_ilab(username, password)
print(run_ilab_query(client, "SELECT COUNT(*) FROM application;"))
print(run_ilab_query(client, "SELECT * FROM agency;"))
print(run_ilab_query(client, "DROP TABLE agency;"))  # should print an ERROR line
client.close()
