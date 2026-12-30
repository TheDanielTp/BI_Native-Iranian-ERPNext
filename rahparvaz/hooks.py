app_name = "rahparvaz"
app_title = "Rah Parvaz"
app_publisher = "Veresk"
app_description = "Custom ERPNext Application for Rah Parvaz Business System"
app_email = "info@veresk.org"
app_license = "mit"

# Apps
# ------------------

# Installed before this app; bench fetches it when the bench lacks it. (HRMS is not needed.)
required_apps = ["frappe/erpnext"]

# The app's icon on the desk's apps screen, after ERPNext (1) and Frappe HR (2). It opens the app's own
# home, which links what the app adds; the same reports stay in ERPNext's Accounts sidebar too.
app_home = "/desk/iranian-accounting"
add_to_apps_screen = [
	{
		"name": "rahparvaz",
		"logo": "/assets/rahparvaz/images/accounting-logo.svg",
		"title": "Iranian Accounting",
		"route": app_home,
		"has_permission": "rahparvaz.apps_screen.has_app_permission",
		"sequence_id": 3,
	}
]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
app_include_css = [
	"/assets/rahparvaz/css/jalali.css",
	"/assets/rahparvaz/css/report_tables.css?v=20261208-1",
	"/assets/rahparvaz/css/ledger_columns.css?v=20261011-1",
	"/assets/rahparvaz/css/persian_input_digits.css?v=20261103-1",
	"/assets/rahparvaz/css/desk_themes.css?v=20261213-2",
	"/assets/rahparvaz/css/firuzeh_theme.css?v=20261208-1",
	"/assets/rahparvaz/css/lajevard_theme.css?v=20261208-1",
	"/assets/rahparvaz/css/zarrin_theme.css?v=20261213-1",
	"/assets/rahparvaz/css/golab_theme.css?v=20261215-1",
]
# The wizard's first fiscal year for Iran is the Jalali year (accounting/charts/fiscal_year.py).
setup_wizard_requires = "/assets/rahparvaz/js/setup_wizard.js?v=20261215-1"

app_include_js = [
	"/assets/rahparvaz/js/tafsili_entry.js?v=20261020-4",
	"/assets/rahparvaz/js/tafsili_masters.js?v=20261228-1",
	"/assets/rahparvaz/js/ledger_navigation.js",
	"/assets/rahparvaz/js/statement_filters.js?v=20261213-1",
	"/assets/rahparvaz/js/statement_switcher.js?v=20261215-2",
	"/assets/rahparvaz/js/voucher_register.js?v=20261230-1",
	"/assets/rahparvaz/js/persian_digits.js?v=20261117-1",
	"/assets/rahparvaz/js/report_tables.js?v=20261008-2",
	"/assets/rahparvaz/js/table_rows.js?v=20261215-1",
	"/assets/rahparvaz/js/ledger_columns.js?v=20261011-1",
	"/assets/rahparvaz/js/performance_statements.js?v=20261215-3",
	"jalali.bundle.js",
	"/assets/rahparvaz/js/desk_themes.js?v=20261213-2",
	"/assets/rahparvaz/js/untranslated_labels.js?v=20261119-1",
	"/assets/rahparvaz/js/report_fiscal_year.js?v=20261215-1",
]

# Route selected standard report calculations through app-owned Jalali adapters.
# The original Report documents, filters, permissions, chart and exports remain intact.
extend_doctype_class = {
	"Report": ["rahparvaz.localization.report_extension.JalaliReportExtension"],
	"Sales Invoice": ["rahparvaz.tafsili.sales_invoice.TafsiliSalesInvoiceExtension"],
	"Purchase Invoice": ["rahparvaz.tafsili.purchase_invoice.TafsiliPurchaseInvoiceExtension"],
	"Payment Entry": ["rahparvaz.tafsili.payment_entry.TafsiliPaymentEntryExtension"],
	"Journal Entry": [
		"rahparvaz.memorandum.journal_entry.JournalEntryMemorandumExtension",
		"rahparvaz.tafsili.posting.TafsiliPostingExtension",
	],
}

# include js, css files in header of web template
web_include_css = "/assets/rahparvaz/css/persian_input_digits.css?v=20261103-1"
web_include_js = "/assets/rahparvaz/js/persian_digits.js?v=20261117-1"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "rahparvaz/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
doctype_js = {
	"Account": [
		"public/js/tafsili_account.js",
		"public/js/memorandum_account.js",
		"public/js/account_classification.js",
		"public/js/account_nature.js",
		"public/js/account_posting_sources.js",
	],
	"Journal Entry": [
		"public/js/tafsili_journal_entry.js",
		"public/js/memorandum_journal_entry.js",
		"public/js/voucher_entry.js",
	],
	"Sales Invoice": "public/js/tafsili_sales_invoice.js",
	"Purchase Invoice": "public/js/tafsili_purchase_invoice.js",
	"Payment Entry": "public/js/tafsili_payment_entry.js",
	"Company": "public/js/tafsili_company.js",
	"Installed Applications": "public/js/custom_app_uninstall.js",
}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "rahparvaz/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "rahparvaz.utils.jinja_methods",
# 	"filters": "rahparvaz.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "rahparvaz.install.before_install"
after_install = "rahparvaz.setup.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "rahparvaz.uninstall.before_uninstall"
# after_uninstall = "rahparvaz.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "rahparvaz.utils.before_app_install"
# after_app_install = "rahparvaz.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "rahparvaz.utils.before_app_uninstall"
# after_app_uninstall = "rahparvaz.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "rahparvaz.build.after_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "rahparvaz.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# Year-end checks
# ---------------
# Before every step of a Year End Closing, ours and other apps' (year_end/closing.py ``hooked_problems``)
rahparvaz_year_end_checks = ["rahparvaz.cheque.terms.year_end_problems"]

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
	"Company": {
		"after_insert": "rahparvaz.accounting.charts.setup.flag_template_company",
		"on_update": "rahparvaz.accounting.charts.setup.build_template_chart",
	},
	"Fiscal Year": {"before_insert": "rahparvaz.accounting.charts.fiscal_year.name_wizard_year"},
	"Account": {
		"before_validate": [
			"rahparvaz.financial_reporting.inheritance.allow_classification_in_child_company",
			"rahparvaz.tafsili.account_tools.inherit_on_create",
		],
		"validate": [
			"rahparvaz.memorandum.accounts.validate_account",
			"rahparvaz.tafsili.account_layers.validate_account",
			"rahparvaz.financial_reporting.validation.validate_account",
			"rahparvaz.accounting.nature.apply_inheritance",
			"rahparvaz.accounting.nature.validate_settings",
			"rahparvaz.financial_reporting.cash_flow.apply_inheritance",
			"rahparvaz.accounting.posting_sources.apply_inheritance",
			"rahparvaz.accounting.charts.validate_account_role",
		],
		"on_update": [
			"rahparvaz.memorandum.accounts.propagate_flag",
			"rahparvaz.financial_reporting.inheritance.propagate_classification",
			"rahparvaz.accounting.nature.propagate",
			"rahparvaz.financial_reporting.cash_flow.propagate",
			"rahparvaz.accounting.posting_sources.propagate",
		],
		"before_rename": "rahparvaz.tafsili.account_layers.before_rename_account",
		"after_rename": "rahparvaz.accounting.nature.clear_cache",
		"on_trash": "rahparvaz.accounting.nature.clear_cache",
	},
	"Journal Entry": {
		"before_insert": "rahparvaz.voucher_entry.copying.drop_copied_fingerprint",
		"validate": [
			"rahparvaz.accounting.document_kinds.validate_closing_type",
			"rahparvaz.tafsili.stages.complete_voucher",
			"rahparvaz.memorandum.journal_entry.validate",
		],
		"before_update_after_submit": "rahparvaz.tafsili.stages.complete_after_submit",
		"on_submit": "rahparvaz.memorandum.journal_entry.on_submit",
		# A cheque's or a year-end closing's voucher is undone through its owner, not on its own form.
		"before_cancel": [
			"rahparvaz.cheque.document.refuse_linked_cancel",
			"rahparvaz.year_end.closing.refuse_linked_cancel",
		],
		"on_cancel": "rahparvaz.memorandum.journal_entry.on_cancel",
		"on_trash": "rahparvaz.memorandum.journal_entry.on_trash",
	},
	"Sales Invoice": {
		"validate": "rahparvaz.tafsili.stages.complete_voucher",
		"before_update_after_submit": "rahparvaz.tafsili.stages.complete_after_submit",
	},
	"Purchase Invoice": {
		"validate": "rahparvaz.tafsili.stages.complete_voucher",
		"before_update_after_submit": "rahparvaz.tafsili.stages.complete_after_submit",
	},
	"Payment Entry": {
		"validate": "rahparvaz.tafsili.stages.complete_voucher",
		"before_update_after_submit": "rahparvaz.tafsili.stages.complete_after_submit",
		"before_cancel": "rahparvaz.cheque.document.refuse_linked_cancel",
	},
	"GL Entry": {
		"before_validate": "rahparvaz.tafsili.stages.complete_gl_entry",
		"validate": [
			"rahparvaz.register.status.validate_gl_entry",
			"rahparvaz.register.lock.validate_gl_entry",
			"rahparvaz.memorandum.accounts.block_gl_entry",
			"rahparvaz.tafsili.stages.validate_gl_entry",
		],
		"after_insert": "rahparvaz.register.core.on_gl_entry",
	},
	"Financial Report Template": {
		"validate": "rahparvaz.financial_reporting.layouts.protect_shipped_layout",
	},
	"Repost Accounting Ledger": {
		"before_validate": "rahparvaz.register.status.before_repost",
	},
	"Tafsili Group": {
		"on_update": "rahparvaz.tafsili.connection.clear_master_doctypes",
		"on_trash": "rahparvaz.tafsili.connection.clear_master_doctypes",
	},
	"Tafsili Leaf": {
		"on_update": "rahparvaz.tafsili.connection.clear_master_doctypes",
		"on_trash": "rahparvaz.tafsili.connection.clear_master_doctypes",
	},
	# The masters a Tafsili account can be connected to keep their connections consistent: the title follows, a merge
	# is checked, a deleted master drops its connections. Every connected doctype, not only the registry's
	# (rahparvaz.tafsili.connection.master_doctypes).
	"*": {
		"before_cancel": "rahparvaz.register.status.before_cancel",
		"before_update_after_submit": "rahparvaz.register.status.before_update_after_submit",
		# Posting sources (accounting/posting_sources.py) and account nature (accounting/nature.py): checked once the voucher's
		# ledger rows exist; a cancel only warns about the nature.
		"on_submit": [
			"rahparvaz.accounting.posting_sources.check_voucher",
			"rahparvaz.accounting.nature.check_voucher",
			"rahparvaz.register.lock.mark_locked_postings",
		],
		"on_cancel": [
			"rahparvaz.register.core.on_cancel",
			"rahparvaz.accounting.nature.warn_on_cancel",
		],
		"on_update": "rahparvaz.tafsili.connection.on_any_update",
		"before_rename": "rahparvaz.tafsili.connection.on_any_before_rename",
		"after_rename": "rahparvaz.tafsili.connection.on_any_after_rename",
		"on_trash": "rahparvaz.tafsili.connection.on_any_trash",
	},
}

boot_session = "rahparvaz.tafsili.connection.boot_session"

# The identity numbers of the parties are validated on save (national code, legal id, economic, registration and postal code).
for _party in ("Customer", "Supplier", "Employee", "Shareholder"):
	doc_events.setdefault(_party, {})["validate"] = "rahparvaz.party_identity.validation.validate"

# A connection must not stop its master from being deleted: the connection is removed with it.
ignore_links_on_delete = ["Tafsili Leaf Reference"]

# Custom fields, property setters, money column widths and shipped records: the same steps on install and migrate.
after_migrate = ["rahparvaz.setup.install.after_migrate"]

# Scheduled Tasks
# ---------------

# scheduler_events = {
# 	"all": [
# 		"rahparvaz.tasks.all"
# 	],
# 	"daily": [
# 		"rahparvaz.tasks.daily"
# 	],
# 	"hourly": [
# 		"rahparvaz.tasks.hourly"
# 	],
# 	"weekly": [
# 		"rahparvaz.tasks.weekly"
# 	],
# 	"monthly": [
# 		"rahparvaz.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "rahparvaz.install.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
# extend_doctype_class = {
# 	"Task": "rahparvaz.custom.task.CustomTaskMixin"
# }

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "rahparvaz.event.get_events"
# }
override_whitelisted_methods = {
	"frappe.desk.query_report.export_query": "rahparvaz.localization.report_export.export_query",
	"frappe.desk.reportview.export_query": "rahparvaz.localization.list_export.export_query",
	"erpnext.accounts.dashboard_chart_source.account_balance_timeline.account_balance_timeline.get": "rahparvaz.localization.account_balance_timeline.get",
	"frappe.core.doctype.user.user.switch_theme": "rahparvaz.localization.desk_theme.switch_theme",
	# Our chart templates in ERPNext's setup wizard and Company form (accounting/charts/setup.py).
	"erpnext.accounts.doctype.account.chart_of_accounts.chart_of_accounts.get_charts_for_country": "rahparvaz.accounting.charts.setup.get_charts_for_country",
	"erpnext.accounts.utils.get_coa": "rahparvaz.accounting.charts.setup.get_coa",
}
pdf_body_html = "rahparvaz.localization.print_dates.pdf_body_html"
jinja = {
	"methods": [
		"rahparvaz.localization.export_dates.date_for_display",
		"rahparvaz.localization.export_dates.datetime_for_display",
		"rahparvaz.localization.number_words.amount_in_words",
		"rahparvaz.register.printing.document_rows",
		"rahparvaz.localization.display_digits.to_persian",
		"rahparvaz.legal_books.printing.legal_book_pages",
	],
}
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "rahparvaz.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["rahparvaz.utils.before_request"]
# after_request = ["rahparvaz.utils.after_request"]

# Job Events
# ----------
# before_job = ["rahparvaz.utils.before_job"]
# after_job = ["rahparvaz.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"rahparvaz.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []
