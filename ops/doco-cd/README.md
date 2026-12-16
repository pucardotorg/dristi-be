# Multi-VM Deployment with doco-cd & SOPS (Staging & Production)

Both **staging** and **production** share the same per-VM Compose files (`docker/vms/docker-compose.<vm>.yml`), parameterized by environment:

* **Deploy configs:** `ops/doco-cd/deploy/<staging|production>/<server1|server2|storage>.yml`
* **Encrypted VM envs:** `docker/vms/env/<staging|production>/<server1|server2|storage>.env`
* **Encrypted doco-cd envs:** `ops/doco-cd/env/<staging|production>.env`

## 1. One-time SOPS Setup (Admin Machine)

1. Install `sops` and `age` on your admin machine (and on all VMs via `dristi-devops` Ansible: `ansible-playbook -i ansible/inventories/production/hosts.yml ansible/playbooks/site.yml --tags sops`).
2. Generate an `age` keypair (or use your existing `sops.txt`):
   ```bash
   age-keygen -o sops.txt
   ```
3. Ensure the `# public key: age1...` value is in `.sops.yaml`.
4. Fill in real secrets in `ops/doco-cd/env/<env>.env` and `docker/vms/env/<env>/*.env`, then encrypt before committing:
   ```bash
   # Staging
   sops -e -i ops/doco-cd/env/staging.env
   sops -e -i docker/vms/env/staging/server1.env
   sops -e -i docker/vms/env/staging/server2.env
   sops -e -i docker/vms/env/staging/storage.env

   # Production
   sops -e -i ops/doco-cd/env/production.env
   sops -e -i docker/vms/env/production/server1.env
   sops -e -i docker/vms/env/production/server2.env
   sops -e -i docker/vms/env/production/storage.env
   ```

## 2. Bootstrap Each Docker VM (from your Admin Machine over SSH)

Run [bootstrap-vm.sh](bootstrap-vm.sh) from your local machine targeting each remote VM (`<user>@<vm-ip>`):

* **Server 1 (`<SERVER1_IP>`):**
  ```bash
  ./ops/doco-cd/bootstrap-vm.sh staging server1 <user>@<SERVER1_IP> ~/.config/sops/age/dristi.txt ~/.ssh/id_hemanth@beehyv
  ```
* **Server 2 (`<SERVER2_IP>`):**
  ```bash
  ./ops/doco-cd/bootstrap-vm.sh staging server2 <user>@<SERVER2_IP> ~/.config/sops/age/dristi.txt ~/.ssh/id_hemanth@beehyv
  ```
* **Storage Server (`<STORAGE_SERVER_IP>`):**
  ```bash
  ./ops/doco-cd/bootstrap-vm.sh staging storage <user>@<STORAGE_SERVER_IP> ~/.config/sops/age/dristi.txt ~/.ssh/id_hemanth@beehyv
  ```

*(Add `--dry-run` to preview stage-by-stage without making changes. Replace `staging` with `production` for production VMs.)*

## 3. Configure Host Nginx on Webserver (`<WEBSERVER_IP>`)

`nginx` runs directly on the VM (not in Docker):

```bash
sed "s/__SERVER1_IP__/<SERVER1_IP>/g" docker/vms/nginx/dristi.conf | sudo tee /etc/nginx/sites-available/dristi.conf >/dev/null
sudo ln -sf /etc/nginx/sites-available/dristi.conf /etc/nginx/sites-enabled/dristi.conf
sudo nginx -t && sudo systemctl reload nginx
```
