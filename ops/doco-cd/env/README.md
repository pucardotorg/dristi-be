# Encrypting `doco-cd` Environment Files with SOPS & Age

Environment files under `ops/doco-cd/env/` are encrypted with [SOPS](https://github.com/getsops/sops) using the `age` public key configured in [`.sops.yaml`](../../../.sops.yaml).

## 1. Export the SOPS Age Key as a Secret

Export **one** of the following in your shell before running `sops`:

```bash
# Option A: path to your age key file
export SOPS_AGE_KEY_FILE=~/.config/sops/age/dristi.txt

# Option B: raw private key as an environment variable
export SOPS_AGE_KEY="$(grep '^AGE-SECRET-KEY-' ~/.config/sops/age/dristi.txt)"
```

> Never commit your private `AGE-SECRET-KEY-...` or `~/.config/sops/age/dristi.txt` to git.

## 2. Encrypt `doco-cd` `.env` Files

Run from the repository root so SOPS picks up [`.sops.yaml`](../../../.sops.yaml):

```bash
sops -e -i ops/doco-cd/env/staging.env
sops -e -i ops/doco-cd/env/production.env
```

## 3. Decrypt or Edit Encrypted Files

```bash
# Print decrypted contents to stdout
sops -d ops/doco-cd/env/staging.env

# Decrypt to a separate file (do not commit the decrypted file)
sops -d ops/doco-cd/env/staging.env > /tmp/dococd-staging.env

# Decrypt in-place (replaces the encrypted file with plaintext)
sops -d -i ops/doco-cd/env/staging.env

# Edit in-place in $EDITOR (decrypts for editing and re-encrypts on save)
sops ops/doco-cd/env/staging.env
```
