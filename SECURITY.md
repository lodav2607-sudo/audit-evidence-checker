# Security and privacy

This tool works locally on caller-provided files. It makes no requests to any network service. It does not promise encrypted storage, identity management, access control, anonymization, legal compliance or sandboxing. Input and output may contain business secrets; keep them in approved storage and restrict access. Do not upload data or real findings to public repositories.

Review input/schema errors and reports only within the approved environment. Use only synthetic examples in external discussions. No supplied CSV cells are executed, and the CSV report writer prefixes formula-like strings for safer spreadsheet viewing. Markdown reports escape source text; open only in trusted renderers. Use a new or empty output directory; existing files are not overwritten. Failed report writes may leave a partial directory; preserve or discard that copy in accordance with your workflow, and rerun into another folder.

Security issues should be reported privately through a maintainer-approved reporting channel when one is available; a dedicated contact channel has not yet been established. Do not publish real-data examples. Do not post secrets in a public issue. Security review of Python/runtime and production deployment has not been undertaken.
