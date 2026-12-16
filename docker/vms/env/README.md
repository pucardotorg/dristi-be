# Encrypting VM Environment Files with SOPS & Age

Environment files under `docker/vms/env/<staging|production>/` (and `ops/doco-cd/env/`) are encrypted with [SOPS](https://github.com/getsops/sops) using the `age` public key configured in [`.sops.yaml`](../../../.sops.yaml).

## 1. Export the SOPS Age Key as a Secret

Your private `age` key file (e.g. `~/.config/sops/age/dristi.txt`) contains lines like:

```text
# created: ...
# public key: age1...
AGE-SECRET-KEY-1...
```

To use it in your shell without passing flags, export **one** of:

* **Key file path** (for local `sops` commands):
  ```bash
  export SOPS_AGE_KEY_FILE=~/.config/sops/age/dristi.txt
  ```

* **Raw private key as an environment variable** (also what `doco-cd` expects in `ops/doco-cd/.env`):
  ```bash
  export SOPS_AGE_KEY="$(grep '^AGE-SECRET-KEY-' ~/.config/sops/age/dristi.txt)"
  ```

> Never commit your private `AGE-SECRET-KEY-...` or `~/.config/sops/age/dristi.txt` to git.

## 2. Encrypt `.env` Files

Run `sops -e -i` from the repository root so SOPS picks up [`.sops.yaml`](../../../.sops.yaml):

```bash
# Staging
sops -e -i docker/vms/env/staging/storage.env
sops -e -i docker/vms/env/staging/server1.env
sops -e -i docker/vms/env/staging/server2.env

# Production
sops -e -i docker/vms/env/production/storage.env
sops -e -i docker/vms/env/production/server1.env
sops -e -i docker/vms/env/production/server2.env
```

*(If you also update `ops/doco-cd/env/<staging|production>.env`, encrypt them with `sops -e -i` the same way.)*

## 3. Decrypt or Edit Encrypted Files

Make sure `SOPS_AGE_KEY` or `SOPS_AGE_KEY_FILE` is exported in your shell, then:

```bash
# Print decrypted contents to stdout
sops -d docker/vms/env/staging/server1.env

# Decrypt to a separate file (do not commit the decrypted file)
sops -d docker/vms/env/staging/server1.env > /tmp/server1.env

# Decrypt in-place (replaces the encrypted file with plaintext)
sops -d -i docker/vms/env/staging/server1.env

# Edit in-place in $EDITOR (decrypts for editing and re-encrypts on save)
sops docker/vms/env/staging/server1.env
```
