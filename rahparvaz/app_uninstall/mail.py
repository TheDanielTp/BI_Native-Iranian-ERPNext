"""The report by email. The account is read while the site is still there; sending needs neither the site nor Frappe."""

import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

TIMEOUT = 60


def outgoing_account():
	"""``(details, None)`` of the site's default outgoing account, or ``(None, why it can't be used)``. The details hold its
	password: they go to the runner through a pipe and nowhere else."""
	import frappe
	from frappe.email.doctype.email_account.email_account import EmailAccount

	if not frappe.db.exists("Email Account", {"enable_outgoing": 1, "default_outgoing": 1}):
		return None, "This site has no default outgoing email account"
	account = EmailAccount.find_default_outgoing()
	if account.auth_method == "OAuth" or account.service == "Frappe Mail":
		return (
			None,
			"The default outgoing email account signs in without a password, which works only from the site",
		)
	details = account.sendmail_config()
	return {
		"server": details["server"],
		"port": details["port"] or (465 if details["use_ssl"] else 587 if details["use_tls"] else 25),
		"security": "ssl" if details["use_ssl"] else "starttls" if details["use_tls"] else None,
		"login": details["login"],
		"password": None if account.no_smtp_authentication else details["password"],
		"sender": account.email_id,
	}, None


def send(account, recipients, subject, text):
	"""Raises when the email can't be sent. With SSL or STARTTLS the server's certificate is checked before it gets the password;
	an account without either is used as it is, like Frappe does."""
	message = EmailMessage()
	message["Subject"], message["From"], message["To"] = subject, account["sender"], ", ".join(recipients)
	message["Date"], message["Message-ID"] = formatdate(localtime=True), make_msgid()
	message.set_content(text)
	context = ssl.create_default_context()
	if account["security"] == "ssl":
		server = smtplib.SMTP_SSL(account["server"], account["port"], timeout=TIMEOUT, context=context)
	else:
		server = smtplib.SMTP(account["server"], account["port"], timeout=TIMEOUT)
	with server:
		if account["security"] == "starttls":
			server.starttls(context=context)
		if account["password"]:
			server.login(account["login"], account["password"])
		server.send_message(message)
