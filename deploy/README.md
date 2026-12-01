# The demo server

opengrowth's public demo runs at <https://api.openhealthtechnology.org/growth/v1/>, on an OHTF server at Hetzner in Helsinki (`R58`). Caddy terminates TLS, under the `/growth/v1` prefix that the RCPCH API uses. Behind it, APISIX strips the prefix and limits how many requests each client makes, in front of opengrowth itself. The server holds no data: it calculates and forgets.

It is open to anyone, and pre-alpha: not for clinical use.

## What is here

| File | What it is |
| --- | --- |
| `compose.yaml` | The stack: opengrowth, pinned to the commit it was built from, behind APISIX and Caddy, pinned by digest. All three run without capabilities, except the one Caddy needs to listen on ports 80 and 443; opengrowth and Caddy also run read-only. |
| `Caddyfile` | TLS, compression, and the fix for opengrowth's trailing-slash redirects behind a prefix. |
| `apisix-config.yaml` | APISIX in standalone mode, with no etcd and no Admin API, keeping no access log. |
| `apisix-routes.yaml` | The route to opengrowth, which strips the prefix, and the rate limit. |

## Deploying

Deploy the current commit, once it is pushed:

```sh
s/deploy
```

or run the `deploy` workflow in GitHub Actions, which deploys `main`. Either one builds the image, checks it with `s/check-container`, copies it to the server over SSH, restarts the stack, and waits until the public address answers with the new commit.

The server keeps the images of its last three Growth deployments. To roll back Growth without changing the gateway files or Clincalc access, run `bash apply-compose.sh --growth-commit <previous-growth-sha>` on the server with a retained image. Do not run `s/deploy` from a pre-testbed checkout against a shared deployment; it would overwrite the gateway configuration.

## Private Clincalc evaluation

Clincalc is opt-in on this shared stack. It uses `/clincalc/v1/` behind the same Caddy and standalone APISIX as `/growth/v1/`; Growth keeps its existing public behaviour. Use synthetic data only. Neither backend nor the APISIX Admin API or metrics endpoint is exposed on a host port.

On the server, `/srv/opengrowth/private/` is a `0700` directory. It is not copied or replaced by an opengrowth deploy. It holds these `0600` files:

- `clincalc.commit`: the full source commit matching a locally loaded `clincalc:<commit>` image. Leave this absent to remove the route and stop Clincalc. Build from the exact committed tree and make that source available at the GitHub revision URL advertised in health and OpenAPI before enabling access.
- `consumers.json`: the list of authorised tester slugs, for example `["alice", "demo-laptop"]`. Use `[]` to disable the route without stopping the backend.
- `<slug>.key`: a unique 32-byte random key encoded as 64 lowercase hex characters. Generate it with `openssl rand -hex 32` redirected into the file under `umask 077`. Deliver it through an approved secret-sharing channel, never in chat, source control, a query string or a command-line argument.

Edit the list or key files, then run `bash apply-compose.sh` from `/srv/opengrowth`. Use this script rather than `docker compose up` so the generated config is mounted. Do not edit private files while a deploy is in progress. The renderer validates the list, writes a content-addressed config and mounts it read-only. Unchanged input produces the same config, so Compose does not recreate the gateway. A change recreates APISIX and may briefly interrupt both namespaces. The Admin API and etcd stay off. To revoke a tester, remove their slug, apply, confirm the old key no longer works, then remove the unused key file. To roll back Clincalc, change `clincalc.commit` to a retained image and apply, using the current tester list rather than restoring old keys.

For the first cutover, save the live Compose, Caddy and APISIX files and `.env` before copying the shared configuration. Keep the running Growth image pin unchanged. If the gateway cutover fails, restore those files and restart the baseline stack; if only Clincalc fails, remove its pin and reapply. Do not restore a historical tester list or generated gateway snapshot.

Testers send `X-API-Key` as a header. The limit starts at 60 requests per minute per key; calculation bodies are limited to 256 KiB and responses are not cached. The OpenAPI document describes the key header and URL. `/clincalc/v1/healthz` reports the running version and `X-Git-Revision`. All Clincalc routes, including health and OpenAPI, require a key at the gateway.

After a change, verify both namespaces from the deployment directory: `python3 check-testbed.py https://api.openhealthtechnology.org --key-file private/<slug>.key --revision "$(cat private/clincalc.commit)"`. The check uses a synthetic BMI example, does not print the key and does not follow redirects. Use a disposable tester entry to rehearse revocation.

### Rehearsal evidence

On 1 December 2026 the shared stack passed on local Compose and on Hetzner in a separate project bound to loopback. Hetzner ran Clincalc `207228c28ba1480fd000e0e631338906bed41ffc` alongside the live Growth revision `db18a8d177e419acf25ab0c9055946886eb558b1`. Checks covered both namespaces, key enforcement, synthetic BMI, body limits, per-key quotas, private metrics, source revision reporting and reapply without a restart. A forced Growth apply preserved the image pin and private files. Removing the Clincalc pin removed the route and stopped its container; re-enabling retained the current tester list without restoring revoked access. The live Compose files and container IDs did not change. This did not exercise a live TLS cutover or a swap to an older Clincalc image.

## Rate limits

Each client address can make 600 requests a minute, counted over a sliding window. Beyond that, APISIX answers 429 with a JSON message, until the rate falls. Caddy tells APISIX the client's address, so a client cannot claim another one.

To change Growth's limit, edit `limit-count` in `apisix-routes.yaml` and deploy. Clincalc's separate limit is in `clincalc-route.json`.

## Metrics and future self-service

Clincalc's route enables the APISIX Prometheus exporter. Its endpoint is on the gateway's container loopback, at `http://127.0.0.1:9091/apisix/prometheus/metrics`; it is not public. Use aggregate request rates, status codes and latency rather than body logs. To add a dashboard later, put Prometheus and Grafana on a private Compose network and restrict Grafana to operators. Review the labels and retention before storing any per-consumer measurements.

The Discourse key-management tool could eventually manage consumer records and revocations through a narrow, audited account service. A reconciler should apply that desired state to the gateway. Do not give the forum direct access to the APISIX Admin API or introduce a second source of truth for keys.

## Looking at it

```sh
ssh -p 2227 deploy@api.openhealthtechnology.org
cd /srv/opengrowth
docker compose ps
docker compose logs --tail 100
```

opengrowth logs one line when it starts. Neither Caddy nor APISIX keeps an access log, or logs the requests the rate limit refuses, so the requests the server receives leave no record. Only a request that fails on the server, for example while a deploy restarts opengrowth, can leave a line in Caddy's or APISIX's error log, naming the client's address and the path, never what the request contained.

## Setting up a server

Any Ubuntu server will do, at Hetzner or elsewhere, if it accepts connections on ports 80 and 443, and SSH on port 2227 or the port in `OPENGROWTH_DEPLOY_PORT`.

1. Have an account on it that can `sudo` without a password, reachable with your own key.
2. Make a deploy key for the workflow, in a private directory: `ssh-keygen -t ed25519 -N "" -C opengrowth-deploy -f DIR/opengrowth-deploy`.
3. Prepare the server: `s/setup-server ADMIN_DESTINATION YOUR_KEY.pub DIR/opengrowth-deploy.pub`. It installs Docker if the server has none, makes the `deploy` user with those two keys, adds the server's host key to your `known_hosts`, and prints the workflow's `DEPLOY_KNOWN_HOSTS` line. The deploy user can run any container, which gives it control of the whole server, so keep its keys to those who deploy.
4. Point `api.openhealthtechnology.org` at the server with A and AAAA records that are not proxied (in Cloudflare, "DNS only"), so that Caddy can obtain its certificate.
5. Give the workflow its secrets, then delete the deploy key's private half, which nothing else needs:

   ```sh
   gh secret set DEPLOY_SSH_KEY --env demo < DIR/opengrowth-deploy
   gh secret set DEPLOY_KNOWN_HOSTS --env demo --body "LINE PRINTED BY s/setup-server"
   ```

   The `demo` environment admits `main` only.
6. Once the records resolve, deploy with `s/deploy`; Caddy obtains its certificate as it starts. For SSH to use your key as the deploy user, give the host an entry in `~/.ssh/config` with `User deploy`, `Port 2227`, and your `IdentityFile`.
