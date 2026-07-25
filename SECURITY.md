# Security Policy

PasteBox is intended for trusted local networks. Do not expose it directly to the public internet unless you have reviewed and added the deployment controls required for your environment.

## Supported Versions

Security fixes are made on the default branch until a formal release policy exists.

## Reporting a Vulnerability

Open a private GitHub security advisory if the repository is hosted on GitHub. If private advisories are not enabled, contact the maintainer directly instead of filing a public issue.

Please include:

- A short description of the vulnerability.
- Reproduction steps.
- Impact and affected configuration.
- Any suggested mitigation.

## Deployment Notes

- Keep `pastebox.cfg` out of git.
- Use strong admin credentials.
- Keep `lan_only = true` unless you have a separate access-control layer.
- Back up the full `data/` directory.
- Treat archived encrypted payloads as sensitive, even though PasteBox cannot decrypt client-side encrypted content.
