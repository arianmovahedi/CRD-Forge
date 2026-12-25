# Tutorials

## BIND9 DNS in a local cluster

1. Run `crdforge` and open **CRDs → Node Configurations → Bind9Configuration**.
2. Set `listen_on`, `allow_query`, and `forwarders`.
3. Add a zone in `zones` (for example `lab.local`, type `master`).
4. Add records: `www A 10.0.0.20`, `api A 10.0.0.21`, `db CNAME www`,
   `mail MX "10 mail.lab.local"`, and TXT records.
5. Press `g` to save. crdforge writes `named.conf` and `db.lab.local`.
6. Copy them to `/etc/bind/`, run `named-checkconf` and
   `named-checkzone lab.local /etc/bind/db.lab.local`, then restart `named`.
7. Test with `dig @<node-ip> www.lab.local A`.
8. For pods, mount the zone in CoreDNS or forward `lab.local` to the node IP.
