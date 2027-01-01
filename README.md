# Browser Plus OIApp

Browser Plus is a separately deployable 21-action Browser OIApp based on the
merged `wyw-ai/loom-oi` Browser worker. It exists so the three human-handoff
actions can be enabled without widening the exports of the existing `browser`
deployment.

## Contract

- App code: `browser-plus`
- Version: `2027.102.3800-plus.1`
- Platform: Linux x64
- Runtime: packaged Node.js plus packaged Chromium
- Actions: the upstream 18 Browser actions plus `create_handoff`,
  `claim_handoff`, and `end_handoff`
- Static exports: all 21 actions are declared in `app.yaml`
- Isolation: non-root, read-only rootfs, all capabilities dropped,
  `no-new-privileges`; `chromium_sandbox:false` is accepted only when the
  worker proves those container facts

The worker stores only the SHA-256 digest of a one-time handoff token. The
operator must differ from the session owner; owner page mutations are blocked
while a handoff is active; close, end, expiry, and revocation all revoke access.

## Scope model

The OIC config uses the upstream Browser `profiles` contract. Each persistent
profile has an alias and an `allowed_callers` list containing a trusted
`access_identity` and `instance_ref`. This keeps the combination account-level
while allowing site policy to expose separate agent, account, and RA profiles:

```json
{
  "state_dir": "/var/lib/browser-plus",
  "profiles": [
    {"alias": "agent", "allowed_callers": [{"access_identity": "<agent-identity>", "instance_ref": "<agent-instance>"}]},
    {"alias": "account", "allowed_callers": [{"access_identity": "<account-identity>", "instance_ref": "<account-instance>"}]},
    {"alias": "ra", "allowed_callers": [{"access_identity": "<ra-identity>", "instance_ref": "<ra-instance>"}]}
  ]
}
```

The identities and instance references are site credentials and must never be
committed. A profile may be shared only by explicitly listing every trusted
caller; no wildcard or implicit RA-public access exists.

## Build

```sh
npm ci
npm run install-browser
npm test
npm run package
```

The build requires Node.js `24.13.0` on Windows x64 or Linux x64. It produces
`dist/browser-plus-<platform>-x64.<zip|tar.gz>`, `checksums.txt`, and
`release-lock.json`. The package contains Node, worker dependencies, Chromium,
contracts, licenses, and the explicit 21-action export manifest.

## DevOps deployment

`deploy/deployment.yaml` is the DevOps source manifest. The package digest is
rendered into `artifacts.app.version` by the release step; do not edit the
placeholder by hand. Deploy through the DevOps OIApp sequence:

```text
inspect → options(launch) → preview → apply → get_operation → inspect
```

Do not deploy the package to the host. The managed OIC runs it inside the
DevOps-managed container, with state under the site's private OIC state
directory. Browser Plus is a new deployment and must not widen or replace the
existing `browser` deployment.

## Acceptance

After deployment, verify:

1. DevOps reports the release healthy and `inspect(updates=true)` is current.
2. OIC reports all 21 actions ready and registered.
3. An agent/account/RA profile can create, inspect, navigate, and close a session.
4. A handoff can be created, claimed by a distinct trusted operator, and ended;
   the owner cannot mutate the page during the handoff.
5. No visible sessions remain after the acceptance run.

## Upstream

Source baseline: `wyw-ai/loom-oi` `71d544d50da55b29b0585d21597b0e265b5c7772`
(Browser worker and handoff contract). This repository is the separate
deployment boundary; protocol changes should first land upstream.
