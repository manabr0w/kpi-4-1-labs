#cloud-config
hostname: lab2-vm
users:
  - name: __USER__
    shell: /bin/bash
    sudo: "ALL=(ALL) NOPASSWD:ALL"
    ssh_authorized_keys:
      - __PUBKEY__
ssh_pwauth: false
disable_root: true
apt:
  primary:
    - arches: [default]
      uri: __MIRROR__
  security:
    - arches: [default]
      uri: __MIRROR__
package_update: true
packages:
  - docker.io
  - docker-compose-v2
  - git
  - make
  - curl
runcmd:
  - usermod -aG docker __USER__
  - systemctl enable --now docker
