"""`crdforge refresh` — re-download the bundled CRD schemas into a directory.

Python port of src/refresh.rs and src/native.rs.

Most third-party CRDs are fetched from their upstream ``config/crd/bases`` paths
or split from a multi-document bundle.  KubeVirt/CDI CRDs are generated from
upstream Go API definitions. Longhorn CRDs and Kubernetes configuration schemas
(Kubeadm, kubelet, kube-proxy, kube-scheduler, controller-manager, Kind,
containerd, CRI-O, CNI, node sysctl/kernel modules, systemd, chrony, etcd and
HAProxy) are authored manually, so they are not listed as downloadable YAML
sources here.
"""
from __future__ import annotations

import json
import os
import urllib.request
from typing import Any, Dict, List

import yaml

SWAGGER_URL = "https://raw.githubusercontent.com/kubernetes/kubernetes/release-1.32/api/openapi-spec/swagger.json"

FILES = [
    ("https://raw.githubusercontent.com/cloudnative-pg/cloudnative-pg/main/config/crd/bases/postgresql.cnpg.io_clusters.yaml", "postgresql.cnpg.io_clusters.yaml"),
    ("https://raw.githubusercontent.com/cloudnative-pg/cloudnative-pg/main/config/crd/bases/postgresql.cnpg.io_backups.yaml", "postgresql.cnpg.io_backups.yaml"),
    ("https://raw.githubusercontent.com/cloudnative-pg/cloudnative-pg/main/config/crd/bases/postgresql.cnpg.io_scheduledbackups.yaml", "postgresql.cnpg.io_scheduledbackups.yaml"),
    ("https://raw.githubusercontent.com/cloudnative-pg/cloudnative-pg/main/config/crd/bases/postgresql.cnpg.io_poolers.yaml", "postgresql.cnpg.io_poolers.yaml"),
    ("https://raw.githubusercontent.com/cloudnative-pg/cloudnative-pg/main/config/crd/bases/postgresql.cnpg.io_imagecatalogs.yaml", "postgresql.cnpg.io_imagecatalogs.yaml"),
    ("https://raw.githubusercontent.com/cloudnative-pg/cloudnative-pg/main/config/crd/bases/postgresql.cnpg.io_clusterimagecatalogs.yaml", "postgresql.cnpg.io_clusterimagecatalogs.yaml"),
    ("https://raw.githubusercontent.com/cloudnative-pg/cloudnative-pg/main/config/crd/bases/postgresql.cnpg.io_databases.yaml", "postgresql.cnpg.io_databases.yaml"),
    ("https://raw.githubusercontent.com/cloudnative-pg/cloudnative-pg/main/config/crd/bases/postgresql.cnpg.io_databaseroles.yaml", "postgresql.cnpg.io_databaseroles.yaml"),
    ("https://raw.githubusercontent.com/cloudnative-pg/cloudnative-pg/main/config/crd/bases/postgresql.cnpg.io_failoverquorums.yaml", "postgresql.cnpg.io_failoverquorums.yaml"),
    ("https://raw.githubusercontent.com/cloudnative-pg/cloudnative-pg/main/config/crd/bases/postgresql.cnpg.io_publications.yaml", "postgresql.cnpg.io_publications.yaml"),
    ("https://raw.githubusercontent.com/cloudnative-pg/cloudnative-pg/main/config/crd/bases/postgresql.cnpg.io_subscriptions.yaml", "postgresql.cnpg.io_subscriptions.yaml"),
    ("https://raw.githubusercontent.com/bank-vaults/vault-operator/main/deploy/crd/bases/vault.banzaicloud.com_vaults.yaml", "vault.banzaicloud.com_vaults.yaml"),
    ("https://raw.githubusercontent.com/hashicorp/vault-secrets-operator/main/config/crd/bases/secrets.hashicorp.com_vaultconnections.yaml", "secrets.hashicorp.com_vaultconnections.yaml"),
    ("https://raw.githubusercontent.com/hashicorp/vault-secrets-operator/main/config/crd/bases/secrets.hashicorp.com_vaultauths.yaml", "secrets.hashicorp.com_vaultauths.yaml"),
    ("https://raw.githubusercontent.com/hashicorp/vault-secrets-operator/main/config/crd/bases/secrets.hashicorp.com_vaultstaticsecrets.yaml", "secrets.hashicorp.com_vaultstaticsecrets.yaml"),
    ("https://raw.githubusercontent.com/hashicorp/vault-secrets-operator/main/config/crd/bases/secrets.hashicorp.com_vaultdynamicsecrets.yaml", "secrets.hashicorp.com_vaultdynamicsecrets.yaml"),
    ("https://raw.githubusercontent.com/hashicorp/vault-secrets-operator/main/config/crd/bases/secrets.hashicorp.com_vaultpkisecrets.yaml", "secrets.hashicorp.com_vaultpkisecrets.yaml"),
    ("https://raw.githubusercontent.com/kubernetes-sigs/gateway-api/main/config/crd/standard/gateway.networking.k8s.io_gatewayclasses.yaml", "gateway.networking.k8s.io_gatewayclasses.yaml"),
    ("https://raw.githubusercontent.com/kubernetes-sigs/gateway-api/main/config/crd/standard/gateway.networking.k8s.io_gateways.yaml", "gateway.networking.k8s.io_gateways.yaml"),
    ("https://raw.githubusercontent.com/kubernetes-sigs/gateway-api/main/config/crd/standard/gateway.networking.k8s.io_httproutes.yaml", "gateway.networking.k8s.io_httproutes.yaml"),
    ("https://raw.githubusercontent.com/kubernetes-sigs/gateway-api/main/config/crd/standard/gateway.networking.k8s.io_grpcroutes.yaml", "gateway.networking.k8s.io_grpcroutes.yaml"),
    ("https://raw.githubusercontent.com/kubernetes-sigs/gateway-api/main/config/crd/standard/gateway.networking.k8s.io_referencegrants.yaml", "gateway.networking.k8s.io_referencegrants.yaml"),
    ("https://raw.githubusercontent.com/projectcapsule/capsule/main/charts/capsule/crds/capsule.clastix.io_tenants.yaml", "capsule.clastix.io_tenants.yaml"),
    ("https://raw.githubusercontent.com/projectcapsule/capsule/main/charts/capsule/crds/capsule.clastix.io_capsuleconfigurations.yaml", "capsule.clastix.io_capsuleconfigurations.yaml"),
    ("https://raw.githubusercontent.com/projectcapsule/capsule/main/charts/capsule/crds/capsule.clastix.io_tenantresources.yaml", "capsule.clastix.io_tenantresources.yaml"),
    ("https://raw.githubusercontent.com/projectcapsule/capsule/main/charts/capsule/crds/capsule.clastix.io_globaltenantresources.yaml", "capsule.clastix.io_globaltenantresources.yaml"),
    ("https://raw.githubusercontent.com/projectcapsule/capsule/main/charts/capsule/crds/capsule.clastix.io_customquotas.yaml", "capsule.clastix.io_customquotas.yaml"),
    ("https://raw.githubusercontent.com/projectcapsule/capsule/main/charts/capsule/crds/capsule.clastix.io_globalcustomquotas.yaml", "capsule.clastix.io_globalcustomquotas.yaml"),
    ("https://raw.githubusercontent.com/projectcapsule/capsule/main/charts/capsule/crds/capsule.clastix.io_resourcepools.yaml", "capsule.clastix.io_resourcepools.yaml"),
    ("https://raw.githubusercontent.com/projectcapsule/capsule/main/charts/capsule/crds/capsule.clastix.io_resourcepoolclaims.yaml", "capsule.clastix.io_resourcepoolclaims.yaml"),
    ("https://raw.githubusercontent.com/projectcapsule/capsule/main/charts/capsule/crds/capsule.clastix.io_quantityledgers.yaml", "capsule.clastix.io_quantityledgers.yaml"),
    ("https://raw.githubusercontent.com/projectcapsule/capsule/main/charts/capsule/crds/capsule.clastix.io_globalresourcequotas.yaml", "capsule.clastix.io_globalresourcequotas.yaml"),
    ("https://raw.githubusercontent.com/projectcapsule/capsule/main/charts/capsule/crds/capsule.clastix.io_tenantowners.yaml", "capsule.clastix.io_tenantowners.yaml"),
    ("https://raw.githubusercontent.com/projectcapsule/capsule/main/charts/capsule/crds/capsule.clastix.io_rulestatuses.yaml", "capsule.clastix.io_rulestatuses.yaml"),
    ("https://raw.githubusercontent.com/kedacore/keda/main/config/crd/bases/keda.sh_scaledobjects.yaml", "keda.sh_scaledobjects.yaml"),
    ("https://raw.githubusercontent.com/kedacore/keda/main/config/crd/bases/keda.sh_scaledjobs.yaml", "keda.sh_scaledjobs.yaml"),
    ("https://raw.githubusercontent.com/kedacore/keda/main/config/crd/bases/keda.sh_triggerauthentications.yaml", "keda.sh_triggerauthentications.yaml"),
    ("https://raw.githubusercontent.com/kedacore/keda/main/config/crd/bases/keda.sh_clustertriggerauthentications.yaml", "keda.sh_clustertriggerauthentications.yaml"),
    ("https://raw.githubusercontent.com/kedacore/keda/main/config/crd/bases/eventing.keda.sh_cloudeventsources.yaml", "eventing.keda.sh_cloudeventsources.yaml"),
    ("https://raw.githubusercontent.com/kedacore/keda/main/config/crd/bases/eventing.keda.sh_clustercloudeventsources.yaml", "eventing.keda.sh_clustercloudeventsources.yaml"),
    ("https://raw.githubusercontent.com/cert-manager/cert-manager/master/deploy/crds/cert-manager.io_certificates.yaml", "cert-manager.io_certificates.yaml"),
    ("https://raw.githubusercontent.com/cert-manager/cert-manager/master/deploy/crds/cert-manager.io_issuers.yaml", "cert-manager.io_issuers.yaml"),
    ("https://raw.githubusercontent.com/cert-manager/cert-manager/master/deploy/crds/cert-manager.io_clusterissuers.yaml", "cert-manager.io_clusterissuers.yaml"),
    ("https://raw.githubusercontent.com/cert-manager/cert-manager/master/deploy/crds/cert-manager.io_certificaterequests.yaml", "cert-manager.io_certificaterequests.yaml"),
    ("https://raw.githubusercontent.com/cert-manager/cert-manager/master/deploy/crds/acme.cert-manager.io_challenges.yaml", "acme.cert-manager.io_challenges.yaml"),
    ("https://raw.githubusercontent.com/cert-manager/cert-manager/master/deploy/crds/acme.cert-manager.io_orders.yaml", "acme.cert-manager.io_orders.yaml"),
    ("https://raw.githubusercontent.com/argoproj/argo-cd/master/manifests/crds/application-crd.yaml", "argoproj.io_applications.yaml"),
    ("https://raw.githubusercontent.com/argoproj/argo-cd/master/manifests/crds/applicationset-crd.yaml", "argoproj.io_applicationsets.yaml"),
    ("https://raw.githubusercontent.com/argoproj/argo-cd/master/manifests/crds/appproject-crd.yaml", "argoproj.io_appprojects.yaml"),
    ("https://raw.githubusercontent.com/argoproj-labs/argocd-operator/master/config/crd/bases/argoproj.io_argocds.yaml", "argoproj.io_argocds.yaml"),
    ("https://raw.githubusercontent.com/argoproj-labs/argocd-operator/master/config/crd/bases/argoproj.io_argocdexports.yaml", "argoproj.io_argocdexports.yaml"),
    ("https://raw.githubusercontent.com/argoproj-labs/argocd-operator/master/config/crd/bases/argoproj.io_namespacemanagements.yaml", "argoproj.io_namespacemanagements.yaml"),
    ("https://raw.githubusercontent.com/argoproj-labs/argocd-operator/master/config/crd/bases/argoproj.io_notificationsconfigurations.yaml", "argoproj.io_notificationsconfigurations.yaml"),
    ("https://raw.githubusercontent.com/argoproj-labs/argocd-operator/master/config/crd/bases/argocd-image-updater.argoproj.io_imageupdaters.yaml", "argocd-image-updater.argoproj.io_imageupdaters.yaml"),
    ("https://raw.githubusercontent.com/kyverno/kyverno/main/config/crds/kyverno/kyverno.io_clusterpolicies.yaml", "kyverno.io_clusterpolicies.yaml"),
    ("https://raw.githubusercontent.com/kyverno/kyverno/main/config/crds/kyverno/kyverno.io_policies.yaml", "kyverno.io_policies.yaml"),
    ("https://raw.githubusercontent.com/kyverno/kyverno/main/config/crds/kyverno/kyverno.io_cleanuppolicies.yaml", "kyverno.io_cleanuppolicies.yaml"),
    ("https://raw.githubusercontent.com/kyverno/kyverno/main/config/crds/kyverno/kyverno.io_clustercleanuppolicies.yaml", "kyverno.io_clustercleanuppolicies.yaml"),
    ("https://raw.githubusercontent.com/kyverno/kyverno/main/config/crds/kyverno/kyverno.io_policyexceptions.yaml", "kyverno.io_policyexceptions.yaml"),
    ("https://raw.githubusercontent.com/kyverno/kyverno/main/config/crds/kyverno/kyverno.io_globalcontextentries.yaml", "kyverno.io_globalcontextentries.yaml"),
    ("https://raw.githubusercontent.com/kyverno/kyverno/main/config/crds/kyverno/kyverno.io_updaterequests.yaml", "kyverno.io_updaterequests.yaml"),
    ("https://raw.githubusercontent.com/kyverno/kyverno/main/config/crds/policies.kyverno.io/policies.kyverno.io_validatingpolicies.yaml", "policies.kyverno.io_validatingpolicies.yaml"),
    ("https://raw.githubusercontent.com/kyverno/kyverno/main/config/crds/policies.kyverno.io/policies.kyverno.io_namespacedvalidatingpolicies.yaml", "policies.kyverno.io_namespacedvalidatingpolicies.yaml"),
    ("https://raw.githubusercontent.com/kyverno/kyverno/main/config/crds/policies.kyverno.io/policies.kyverno.io_mutatingpolicies.yaml", "policies.kyverno.io_mutatingpolicies.yaml"),
    ("https://raw.githubusercontent.com/kyverno/kyverno/main/config/crds/policies.kyverno.io/policies.kyverno.io_namespacedmutatingpolicies.yaml", "policies.kyverno.io_namespacedmutatingpolicies.yaml"),
    ("https://raw.githubusercontent.com/kyverno/kyverno/main/config/crds/policies.kyverno.io/policies.kyverno.io_generatingpolicies.yaml", "policies.kyverno.io_generatingpolicies.yaml"),
    ("https://raw.githubusercontent.com/kyverno/kyverno/main/config/crds/policies.kyverno.io/policies.kyverno.io_namespacedgeneratingpolicies.yaml", "policies.kyverno.io_namespacedgeneratingpolicies.yaml"),
    ("https://raw.githubusercontent.com/kyverno/kyverno/main/config/crds/policies.kyverno.io/policies.kyverno.io_deletingpolicies.yaml", "policies.kyverno.io_deletingpolicies.yaml"),
    ("https://raw.githubusercontent.com/kyverno/kyverno/main/config/crds/policies.kyverno.io/policies.kyverno.io_namespaceddeletingpolicies.yaml", "policies.kyverno.io_namespaceddeletingpolicies.yaml"),
    ("https://raw.githubusercontent.com/kyverno/kyverno/main/config/crds/policies.kyverno.io/policies.kyverno.io_imagevalidatingpolicies.yaml", "policies.kyverno.io_imagevalidatingpolicies.yaml"),
    ("https://raw.githubusercontent.com/kyverno/kyverno/main/config/crds/policies.kyverno.io/policies.kyverno.io_namespacedimagevalidatingpolicies.yaml", "policies.kyverno.io_namespacedimagevalidatingpolicies.yaml"),
    ("https://raw.githubusercontent.com/kyverno/kyverno/main/config/crds/policies.kyverno.io/policies.kyverno.io_policyexceptions.yaml", "policies.kyverno.io_policyexceptions.yaml"),
    ("https://raw.githubusercontent.com/kyverno/kyverno/main/config/crds/policyreport/wgpolicyk8s.io_policyreports.yaml", "wgpolicyk8s.io_policyreports.yaml"),
    ("https://raw.githubusercontent.com/kyverno/kyverno/main/config/crds/policyreport/wgpolicyk8s.io_clusterpolicyreports.yaml", "wgpolicyk8s.io_clusterpolicyreports.yaml"),
    ("https://raw.githubusercontent.com/kyverno/kyverno/main/config/crds/reports/reports.kyverno.io_ephemeralreports.yaml", "reports.kyverno.io_ephemeralreports.yaml"),
    ("https://raw.githubusercontent.com/kyverno/kyverno/main/config/crds/reports/reports.kyverno.io_clusterephemeralreports.yaml", "reports.kyverno.io_clusterephemeralreports.yaml"),
    ("https://raw.githubusercontent.com/prometheus-operator/prometheus-operator/main/example/prometheus-operator-crd/monitoring.coreos.com_prometheuses.yaml", "monitoring.coreos.com_prometheuses.yaml"),
    ("https://raw.githubusercontent.com/prometheus-operator/prometheus-operator/main/example/prometheus-operator-crd/monitoring.coreos.com_alertmanagers.yaml", "monitoring.coreos.com_alertmanagers.yaml"),
    ("https://raw.githubusercontent.com/prometheus-operator/prometheus-operator/main/example/prometheus-operator-crd/monitoring.coreos.com_prometheusrules.yaml", "monitoring.coreos.com_prometheusrules.yaml"),
    ("https://raw.githubusercontent.com/prometheus-operator/prometheus-operator/main/example/prometheus-operator-crd/monitoring.coreos.com_servicemonitors.yaml", "monitoring.coreos.com_servicemonitors.yaml"),
    ("https://raw.githubusercontent.com/prometheus-operator/prometheus-operator/main/example/prometheus-operator-crd/monitoring.coreos.com_podmonitors.yaml", "monitoring.coreos.com_podmonitors.yaml"),
    ("https://raw.githubusercontent.com/prometheus-operator/prometheus-operator/main/example/prometheus-operator-crd/monitoring.coreos.com_probes.yaml", "monitoring.coreos.com_probes.yaml"),
    ("https://raw.githubusercontent.com/prometheus-operator/prometheus-operator/main/example/prometheus-operator-crd/monitoring.coreos.com_thanosrulers.yaml", "monitoring.coreos.com_thanosrulers.yaml"),
    ("https://raw.githubusercontent.com/prometheus-operator/prometheus-operator/main/example/prometheus-operator-crd/monitoring.coreos.com_scrapeconfigs.yaml", "monitoring.coreos.com_scrapeconfigs.yaml"),
    ("https://raw.githubusercontent.com/prometheus-operator/prometheus-operator/main/example/prometheus-operator-crd/monitoring.coreos.com_prometheusagents.yaml", "monitoring.coreos.com_prometheusagents.yaml"),
    ("https://raw.githubusercontent.com/prometheus-operator/prometheus-operator/main/example/prometheus-operator-crd/monitoring.coreos.com_alertmanagerconfigs.yaml", "monitoring.coreos.com_alertmanagerconfigs.yaml"),
    ("https://raw.githubusercontent.com/jaegertracing/jaeger-operator/main/config/crd/bases/jaegertracing.io_jaegers.yaml", "jaegertracing.io_jaegers.yaml"),
    ("https://raw.githubusercontent.com/argoproj/argo-rollouts/master/manifests/crds/rollout-crd.yaml", "argoproj.io_rollouts.yaml"),
    ("https://raw.githubusercontent.com/argoproj/argo-rollouts/master/manifests/crds/analysis-run-crd.yaml", "argoproj.io_analysisruns.yaml"),
    ("https://raw.githubusercontent.com/argoproj/argo-rollouts/master/manifests/crds/analysis-template-crd.yaml", "argoproj.io_analysistemplates.yaml"),
    ("https://raw.githubusercontent.com/argoproj/argo-rollouts/master/manifests/crds/cluster-analysis-template-crd.yaml", "argoproj.io_clusteranalysistemplates.yaml"),
    ("https://raw.githubusercontent.com/argoproj/argo-rollouts/master/manifests/crds/experiment-crd.yaml", "argoproj.io_experiments.yaml"),
    ("https://raw.githubusercontent.com/argoproj/argo-rollouts/master/manifests/crds/rollout-plugin-crd.yaml", "argoproj.io_rolloutplugins.yaml"),
    ("https://raw.githubusercontent.com/velero-io/velero/main/config/crd/v1/bases/velero.io_backups.yaml", "velero.io_backups.yaml"),
    ("https://raw.githubusercontent.com/velero-io/velero/main/config/crd/v1/bases/velero.io_restores.yaml", "velero.io_restores.yaml"),
    ("https://raw.githubusercontent.com/velero-io/velero/main/config/crd/v1/bases/velero.io_schedules.yaml", "velero.io_schedules.yaml"),
    ("https://raw.githubusercontent.com/velero-io/velero/main/config/crd/v1/bases/velero.io_backupstoragelocations.yaml", "velero.io_backupstoragelocations.yaml"),
    ("https://raw.githubusercontent.com/velero-io/velero/main/config/crd/v1/bases/velero.io_volumesnapshotlocations.yaml", "velero.io_volumesnapshotlocations.yaml"),
    ("https://raw.githubusercontent.com/velero-io/velero/main/config/crd/v1/bases/velero.io_backuprepositories.yaml", "velero.io_backuprepositories.yaml"),
    ("https://raw.githubusercontent.com/velero-io/velero/main/config/crd/v1/bases/velero.io_deletebackuprequests.yaml", "velero.io_deletebackuprequests.yaml"),
    ("https://raw.githubusercontent.com/velero-io/velero/main/config/crd/v1/bases/velero.io_downloadrequests.yaml", "velero.io_downloadrequests.yaml"),
    ("https://raw.githubusercontent.com/velero-io/velero/main/config/crd/v1/bases/velero.io_podvolumebackups.yaml", "velero.io_podvolumebackups.yaml"),
    ("https://raw.githubusercontent.com/velero-io/velero/main/config/crd/v1/bases/velero.io_podvolumerestores.yaml", "velero.io_podvolumerestores.yaml"),
    ("https://raw.githubusercontent.com/velero-io/velero/main/config/crd/v1/bases/velero.io_serverstatusrequests.yaml", "velero.io_serverstatusrequests.yaml"),
    ("https://raw.githubusercontent.com/velero-io/velero/main/config/crd/v2alpha1/bases/velero.io_datauploads.yaml", "velero.io_datauploads.yaml"),
    ("https://raw.githubusercontent.com/velero-io/velero/main/config/crd/v2alpha1/bases/velero.io_datadownloads.yaml", "velero.io_datadownloads.yaml"),
    ("https://raw.githubusercontent.com/elastic/cloud-on-k8s/main/config/crds/v1/resources/elasticsearch.k8s.elastic.co_elasticsearches.yaml", "elasticsearch.k8s.elastic.co_elasticsearches.yaml"),
    ("https://raw.githubusercontent.com/elastic/cloud-on-k8s/main/config/crds/v1/resources/kibana.k8s.elastic.co_kibanas.yaml", "kibana.k8s.elastic.co_kibanas.yaml"),
    ("https://raw.githubusercontent.com/elastic/cloud-on-k8s/main/config/crds/v1/resources/agent.k8s.elastic.co_agents.yaml", "agent.k8s.elastic.co_agents.yaml"),
    ("https://raw.githubusercontent.com/elastic/cloud-on-k8s/main/config/crds/v1/resources/apm.k8s.elastic.co_apmservers.yaml", "apm.k8s.elastic.co_apmservers.yaml"),
    ("https://raw.githubusercontent.com/elastic/cloud-on-k8s/main/config/crds/v1/resources/beat.k8s.elastic.co_beats.yaml", "beat.k8s.elastic.co_beats.yaml"),
    ("https://raw.githubusercontent.com/elastic/cloud-on-k8s/main/config/crds/v1/resources/logstash.k8s.elastic.co_logstashes.yaml", "logstash.k8s.elastic.co_logstashes.yaml"),
    ("https://raw.githubusercontent.com/elastic/cloud-on-k8s/main/config/crds/v1/resources/enterprisesearch.k8s.elastic.co_enterprisesearches.yaml", "enterprisesearch.k8s.elastic.co_enterprisesearches.yaml"),
    ("https://raw.githubusercontent.com/elastic/cloud-on-k8s/main/config/crds/v1/resources/maps.k8s.elastic.co_elasticmapsservers.yaml", "maps.k8s.elastic.co_elasticmapsservers.yaml"),
    ("https://raw.githubusercontent.com/elastic/cloud-on-k8s/main/config/crds/v1/resources/autoscaling.k8s.elastic.co_elasticsearchautoscalers.yaml", "autoscaling.k8s.elastic.co_elasticsearchautoscalers.yaml"),
    ("https://raw.githubusercontent.com/elastic/cloud-on-k8s/main/config/crds/v1/resources/stackconfigpolicy.k8s.elastic.co_stackconfigpolicies.yaml", "stackconfigpolicy.k8s.elastic.co_stackconfigpolicies.yaml"),
    ("https://raw.githubusercontent.com/elastic/cloud-on-k8s/main/config/crds/v1/resources/packageregistry.k8s.elastic.co_packageregistries.yaml", "packageregistry.k8s.elastic.co_packageregistries.yaml"),
    ("https://raw.githubusercontent.com/elastic/cloud-on-k8s/main/config/crds/v1/resources/autoops.k8s.elastic.co_autoopsagentpolicies.yaml", "autoops.k8s.elastic.co_autoopsagentpolicies.yaml"),
    ("https://raw.githubusercontent.com/grafana/grafana-operator/master/config/crd/bases/grafana.integreatly.org_grafanas.yaml", "grafana.integreatly.org_grafanas.yaml"),
    ("https://raw.githubusercontent.com/grafana/grafana-operator/master/config/crd/bases/grafana.integreatly.org_grafanadashboards.yaml", "grafana.integreatly.org_grafanadashboards.yaml"),
    ("https://raw.githubusercontent.com/grafana/grafana-operator/master/config/crd/bases/grafana.integreatly.org_grafanadatasources.yaml", "grafana.integreatly.org_grafanadatasources.yaml"),
    ("https://raw.githubusercontent.com/grafana/grafana-operator/master/config/crd/bases/grafana.integreatly.org_grafanaalertrulegroups.yaml", "grafana.integreatly.org_grafanaalertrulegroups.yaml"),
    ("https://raw.githubusercontent.com/grafana/grafana-operator/master/config/crd/bases/grafana.integreatly.org_grafanacontactpoints.yaml", "grafana.integreatly.org_grafanacontactpoints.yaml"),
    ("https://raw.githubusercontent.com/grafana/grafana-operator/master/config/crd/bases/grafana.integreatly.org_grafanafolders.yaml", "grafana.integreatly.org_grafanafolders.yaml"),
    ("https://raw.githubusercontent.com/grafana/grafana-operator/master/config/crd/bases/grafana.integreatly.org_grafanalibrarypanels.yaml", "grafana.integreatly.org_grafanalibrarypanels.yaml"),
    ("https://raw.githubusercontent.com/grafana/grafana-operator/master/config/crd/bases/grafana.integreatly.org_grafanamanifests.yaml", "grafana.integreatly.org_grafanamanifests.yaml"),
    ("https://raw.githubusercontent.com/grafana/grafana-operator/master/config/crd/bases/grafana.integreatly.org_grafanamutetimings.yaml", "grafana.integreatly.org_grafanamutetimings.yaml"),
    ("https://raw.githubusercontent.com/grafana/grafana-operator/master/config/crd/bases/grafana.integreatly.org_grafananotificationpolicies.yaml", "grafana.integreatly.org_grafananotificationpolicies.yaml"),
    ("https://raw.githubusercontent.com/grafana/grafana-operator/master/config/crd/bases/grafana.integreatly.org_grafananotificationpolicyroutes.yaml", "grafana.integreatly.org_grafananotificationpolicyroutes.yaml"),
    ("https://raw.githubusercontent.com/grafana/grafana-operator/master/config/crd/bases/grafana.integreatly.org_grafananotificationtemplates.yaml", "grafana.integreatly.org_grafananotificationtemplates.yaml"),
    ("https://raw.githubusercontent.com/grafana/grafana-operator/master/config/crd/bases/grafana.integreatly.org_grafanaserviceaccounts.yaml", "grafana.integreatly.org_grafanaserviceaccounts.yaml"),
    ("https://raw.githubusercontent.com/grafana/grafana-operator/master/config/crd/bases/grafana.integreatly.org_grafanasilences.yaml", "grafana.integreatly.org_grafanasilences.yaml"),
    ("https://raw.githubusercontent.com/grafana-community/loki-operator/main/config/crd/bases/loki.grafana.com_lokistacks.yaml", "loki.grafana.com_lokistacks.yaml"),
    ("https://raw.githubusercontent.com/grafana-community/loki-operator/main/config/crd/bases/loki.grafana.com_alertingrules.yaml", "loki.grafana.com_alertingrules.yaml"),
    ("https://raw.githubusercontent.com/grafana-community/loki-operator/main/config/crd/bases/loki.grafana.com_recordingrules.yaml", "loki.grafana.com_recordingrules.yaml"),
    ("https://raw.githubusercontent.com/grafana-community/loki-operator/main/config/crd/bases/loki.grafana.com_rulerconfigs.yaml", "loki.grafana.com_rulerconfigs.yaml"),
    ("https://raw.githubusercontent.com/open-telemetry/opentelemetry-operator/main/config/crd/bases/opentelemetry.io_opentelemetrycollectors.yaml", "opentelemetry.io_opentelemetrycollectors.yaml"),
    ("https://raw.githubusercontent.com/open-telemetry/opentelemetry-operator/main/config/crd/bases/opentelemetry.io_targetallocators.yaml", "opentelemetry.io_targetallocators.yaml"),
    ("https://raw.githubusercontent.com/open-telemetry/opentelemetry-operator/main/config/crd/bases/opentelemetry.io_opampbridges.yaml", "opentelemetry.io_opampbridges.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2/ciliumnetworkpolicies.yaml", "cilium.io_ciliumnetworkpolicies.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2/ciliumclusterwidenetworkpolicies.yaml", "cilium.io_ciliumclusterwidenetworkpolicies.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2/ciliumcidrgroups.yaml", "cilium.io_ciliumcidrgroups.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2/ciliumlocalredirectpolicies.yaml", "cilium.io_ciliumlocalredirectpolicies.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2/ciliumegressgatewaypolicies.yaml", "cilium.io_ciliumegressgatewaypolicies.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2/ciliumloadbalancerippools.yaml", "cilium.io_ciliumloadbalancerippools.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2/ciliumbgpadvertisements.yaml", "cilium.io_ciliumbgpadvertisements.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2/ciliumbgpclusterconfigs.yaml", "cilium.io_ciliumbgpclusterconfigs.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2/ciliumbgppeerconfigs.yaml", "cilium.io_ciliumbgppeerconfigs.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2/ciliumbgpnodeconfigs.yaml", "cilium.io_ciliumbgpnodeconfigs.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2/ciliumbgpnodeconfigoverrides.yaml", "cilium.io_ciliumbgpnodeconfigoverrides.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2/ciliumclusterwideenvoyconfigs.yaml", "cilium.io_ciliumclusterwideenvoyconfigs.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2/ciliumenvoyconfigs.yaml", "cilium.io_ciliumenvoyconfigs.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2/ciliumnodeconfigs.yaml", "cilium.io_ciliumnodeconfigs.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2alpha1/ciliumdatapathplugins.yaml", "cilium.io_ciliumdatapathplugins.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2/ciliumendpoints.yaml", "cilium.io_ciliumendpoints.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2alpha1/ciliumendpointslices.yaml", "cilium.io_ciliumendpointslices.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2alpha1/ciliumgatewayclassconfigs.yaml", "cilium.io_ciliumgatewayclassconfigs.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2/ciliumidentities.yaml", "cilium.io_ciliumidentities.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2alpha1/ciliuml2announcementpolicies.yaml", "cilium.io_ciliuml2announcementpolicies.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2alpha1/ciliumnetworkdriverclusterconfigs.yaml", "cilium.io_ciliumnetworkdriverclusterconfigs.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2alpha1/ciliumnetworkdrivernodeconfigs.yaml", "cilium.io_ciliumnetworkdrivernodeconfigs.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2/ciliumnodes.yaml", "cilium.io_ciliumnodes.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2alpha1/ciliumpodippools.yaml", "cilium.io_ciliumpodippools.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2alpha1/ciliumqosclasses.yaml", "cilium.io_ciliumqosclasses.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2alpha1/ciliumqosmechanisms.yaml", "cilium.io_ciliumqosmechanisms.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2alpha1/ciliumqospolicies.yaml", "cilium.io_ciliumqospolicies.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2alpha1/ciliumresourceippools.yaml", "cilium.io_ciliumresourceippools.yaml"),
    ("https://raw.githubusercontent.com/cilium/cilium/main/pkg/k8s/apis/cilium.io/client/crds/v2alpha1/ciliumresourcenetworkconfigs.yaml", "cilium.io_ciliumresourcenetworkconfigs.yaml"),
    ("https://raw.githubusercontent.com/kubernetes-sigs/gateway-api/main/config/crd/standard/gateway.networking.k8s.io_backendtlspolicies.yaml", "gateway.networking.k8s.io_backendtlspolicies.yaml"),
    ("https://raw.githubusercontent.com/kubernetes-sigs/gateway-api/main/config/crd/standard/gateway.networking.k8s.io_listenersets.yaml", "gateway.networking.k8s.io_listenersets.yaml"),
    ("https://raw.githubusercontent.com/kubernetes-sigs/gateway-api/main/config/crd/standard/gateway.networking.k8s.io_tcproutes.yaml", "gateway.networking.k8s.io_tcproutes.yaml"),
    ("https://raw.githubusercontent.com/kubernetes-sigs/gateway-api/main/config/crd/standard/gateway.networking.k8s.io_tlsroutes.yaml", "gateway.networking.k8s.io_tlsroutes.yaml"),
    ("https://raw.githubusercontent.com/kubernetes-sigs/gateway-api/main/config/crd/standard/gateway.networking.k8s.io_udproutes.yaml", "gateway.networking.k8s.io_udproutes.yaml"),
    ("https://raw.githubusercontent.com/hashicorp/vault-secrets-operator/main/config/crd/bases/secrets.hashicorp.com_csisecrets.yaml", "secrets.hashicorp.com_csisecrets.yaml"),
    ("https://raw.githubusercontent.com/hashicorp/vault-secrets-operator/main/config/crd/bases/secrets.hashicorp.com_secrettransformations.yaml", "secrets.hashicorp.com_secrettransformations.yaml"),
    ("https://raw.githubusercontent.com/hashicorp/vault-secrets-operator/main/config/crd/bases/secrets.hashicorp.com_vaultauthglobals.yaml", "secrets.hashicorp.com_vaultauthglobals.yaml"),
    ("https://raw.githubusercontent.com/open-telemetry/opentelemetry-operator/main/config/crd/bases/opentelemetry.io_clusterobservabilities.yaml", "opentelemetry.io_clusterobservabilities.yaml"),
    ("https://raw.githubusercontent.com/open-telemetry/opentelemetry-operator/main/config/crd/bases/opentelemetry.io_instrumentations.yaml", "opentelemetry.io_instrumentations.yaml"),
    ("https://raw.githubusercontent.com/grafana-community/loki-operator/main/config/crd/bases/config.grafana.com_projectconfigs.yaml", "config.grafana.com_projectconfigs.yaml"),
    ("https://raw.githubusercontent.com/strimzi/strimzi-kafka-operator/main/packaging/install/cluster-operator/042-Crd-strimzipodset.yaml", "core.strimzi.io_strimzipodsets.yaml"),
    ("https://raw.githubusercontent.com/strimzi/strimzi-kafka-operator/main/packaging/install/cluster-operator/046-Crd-kafkabridge.yaml", "kafka.strimzi.io_kafkabridges.yaml"),
    ("https://raw.githubusercontent.com/strimzi/strimzi-kafka-operator/main/packaging/install/cluster-operator/047-Crd-kafkaconnector.yaml", "kafka.strimzi.io_kafkaconnectors.yaml"),
    ("https://raw.githubusercontent.com/strimzi/strimzi-kafka-operator/main/packaging/install/cluster-operator/041-Crd-kafkaconnect.yaml", "kafka.strimzi.io_kafkaconnects.yaml"),
    ("https://raw.githubusercontent.com/strimzi/strimzi-kafka-operator/main/packaging/install/cluster-operator/048-Crd-kafkamirrormaker2.yaml", "kafka.strimzi.io_kafkamirrormaker2s.yaml"),
    ("https://raw.githubusercontent.com/strimzi/strimzi-kafka-operator/main/packaging/install/cluster-operator/045-Crd-kafkanodepool.yaml", "kafka.strimzi.io_kafkanodepools.yaml"),
    ("https://raw.githubusercontent.com/strimzi/strimzi-kafka-operator/main/packaging/install/cluster-operator/049-Crd-kafkarebalance.yaml", "kafka.strimzi.io_kafkarebalances.yaml"),
    ("https://raw.githubusercontent.com/strimzi/strimzi-kafka-operator/main/packaging/install/cluster-operator/040-Crd-kafka.yaml", "kafka.strimzi.io_kafkas.yaml"),
    ("https://raw.githubusercontent.com/strimzi/strimzi-kafka-operator/main/packaging/install/cluster-operator/043-Crd-kafkatopic.yaml", "kafka.strimzi.io_kafkatopics.yaml"),
    ("https://raw.githubusercontent.com/strimzi/strimzi-kafka-operator/main/packaging/install/cluster-operator/044-Crd-kafkauser.yaml", "kafka.strimzi.io_kafkausers.yaml"),
    ("https://raw.githubusercontent.com/metallb/metallb/main/config/crd/bases/metallb.io_bfdprofiles.yaml", "metallb.io_bfdprofiles.yaml"),
    ("https://raw.githubusercontent.com/metallb/metallb/main/config/crd/bases/metallb.io_bgpadvertisements.yaml", "metallb.io_bgpadvertisements.yaml"),
    ("https://raw.githubusercontent.com/metallb/metallb/main/config/crd/bases/metallb.io_bgppeers.yaml", "metallb.io_bgppeers.yaml"),
    ("https://raw.githubusercontent.com/metallb/metallb/main/config/crd/bases/metallb.io_communities.yaml", "metallb.io_communities.yaml"),
    ("https://raw.githubusercontent.com/metallb/metallb/main/config/crd/bases/metallb.io_ipaddresspools.yaml", "metallb.io_ipaddresspools.yaml"),
    ("https://raw.githubusercontent.com/metallb/metallb/main/config/crd/bases/metallb.io_l2advertisements.yaml", "metallb.io_l2advertisements.yaml"),
    ("https://raw.githubusercontent.com/external-secrets/external-secrets/main/config/crds/bases/external-secrets.io_clusterexternalsecrets.yaml", "external-secrets.io_clusterexternalsecrets.yaml"),
    ("https://raw.githubusercontent.com/external-secrets/external-secrets/main/config/crds/bases/external-secrets.io_clusterpushsecrets.yaml", "external-secrets.io_clusterpushsecrets.yaml"),
    ("https://raw.githubusercontent.com/external-secrets/external-secrets/main/config/crds/bases/external-secrets.io_clustersecretstores.yaml", "external-secrets.io_clustersecretstores.yaml"),
    ("https://raw.githubusercontent.com/external-secrets/external-secrets/main/config/crds/bases/external-secrets.io_externalsecrets.yaml", "external-secrets.io_externalsecrets.yaml"),
    ("https://raw.githubusercontent.com/external-secrets/external-secrets/main/config/crds/bases/external-secrets.io_pushsecrets.yaml", "external-secrets.io_pushsecrets.yaml"),
    ("https://raw.githubusercontent.com/external-secrets/external-secrets/main/config/crds/bases/external-secrets.io_secretstores.yaml", "external-secrets.io_secretstores.yaml"),
]

BUNDLES = [
    "https://raw.githubusercontent.com/rook/rook/master/deploy/examples/crds.yaml",
    "https://raw.githubusercontent.com/traefik/traefik/master/docs/content/reference/dynamic-configuration/kubernetes-crd-definition-v1.yml",
    "https://raw.githubusercontent.com/istio/istio/master/manifests/charts/base/files/crd-all.gen.yaml",
]

NATIVE = [
    {"key": "pod", "kind": "Pod", "api_version": "v1", "definition": "io.k8s.api.core.v1.Pod", "blurb": "Smallest deployable unit: one or more containers sharing storage and network"},
    {"key": "namespace", "kind": "Namespace", "api_version": "v1", "definition": "io.k8s.api.core.v1.Namespace", "blurb": "Virtual cluster boundary scoping names and quotas"},
    {"key": "configmap", "kind": "ConfigMap", "api_version": "v1", "definition": "io.k8s.api.core.v1.ConfigMap", "blurb": "Non-confidential configuration data for pods to consume"},
    {"key": "secret", "kind": "Secret", "api_version": "v1", "definition": "io.k8s.api.core.v1.Secret", "blurb": "Sensitive data (base64) consumed by pods"},
    {"key": "serviceaccount", "kind": "ServiceAccount", "api_version": "v1", "definition": "io.k8s.api.core.v1.ServiceAccount", "blurb": "Identity pods use when talking to the API server"},
    {"key": "limitrange", "kind": "LimitRange", "api_version": "v1", "definition": "io.k8s.api.core.v1.LimitRange", "blurb": "Default/min/max resource constraints per object in a namespace"},
    {"key": "persistentvolume", "kind": "PersistentVolume", "api_version": "v1", "definition": "io.k8s.api.core.v1.PersistentVolume", "blurb": "Cluster-wide storage resource provisioned by an admin"},
    {"key": "persistentvolumeclaim", "kind": "PersistentVolumeClaim", "api_version": "v1", "definition": "io.k8s.api.core.v1.PersistentVolumeClaim", "blurb": "A user's request for storage from a PersistentVolume"},
    {"key": "deployment", "kind": "Deployment", "api_version": "apps/v1", "definition": "io.k8s.api.apps.v1.Deployment", "blurb": "Rolling-managed set of identical pods"},
    {"key": "job", "kind": "Job", "api_version": "batch/v1", "definition": "io.k8s.api.batch.v1.Job", "blurb": "Runs pods to completion, retries until successful"},
    {"key": "cronjob", "kind": "CronJob", "api_version": "batch/v1", "definition": "io.k8s.api.batch.v1.CronJob", "blurb": "Runs Jobs on a cron schedule"},
    {"key": "poddisruptionbudget", "kind": "PodDisruptionBudget", "api_version": "policy/v1", "definition": "io.k8s.api.policy.v1.PodDisruptionBudget", "blurb": "How many replicas may be down during voluntary disruptions"},
    {"key": "role", "kind": "Role", "api_version": "rbac.authorization.k8s.io/v1", "definition": "io.k8s.api.rbac.v1.Role", "blurb": "Namespaced RBAC permission rules"},
    {"key": "clusterrole", "kind": "ClusterRole", "api_version": "rbac.authorization.k8s.io/v1", "definition": "io.k8s.api.rbac.v1.ClusterRole", "blurb": "Cluster-wide RBAC permission rules"},
    {"key": "rolebinding", "kind": "RoleBinding", "api_version": "rbac.authorization.k8s.io/v1", "definition": "io.k8s.api.rbac.v1.RoleBinding", "blurb": "Grants a Role/ClusterRole to subjects in a namespace"},
    {"key": "clusterrolebinding", "kind": "ClusterRoleBinding", "api_version": "rbac.authorization.k8s.io/v1", "definition": "io.k8s.api.rbac.v1.ClusterRoleBinding", "blurb": "Grants a ClusterRole cluster-wide to subjects"},
    {"key": "ingress", "kind": "Ingress", "api_version": "networking.k8s.io/v1", "definition": "io.k8s.api.networking.v1.Ingress", "blurb": "HTTP(S) routing from outside the cluster to services"},
    {"key": "networkpolicy", "kind": "NetworkPolicy", "api_version": "networking.k8s.io/v1", "definition": "io.k8s.api.networking.v1.NetworkPolicy", "blurb": "Allowed network traffic flows for pods"},
    {"key": "storageclass", "kind": "StorageClass", "api_version": "storage.k8s.io/v1", "definition": "io.k8s.api.storage.v1.StorageClass", "blurb": "Parameters for dynamically provisioned PersistentVolumes"},
    {"key": "mutatingwebhookconfiguration", "kind": "MutatingWebhookConfiguration", "api_version": "admissionregistration.k8s.io/v1", "definition": "io.k8s.api.admissionregistration.v1.MutatingWebhookConfiguration", "blurb": "Registers mutating admission webhooks"},
    {"key": "validatingwebhookconfiguration", "kind": "ValidatingWebhookConfiguration", "api_version": "admissionregistration.k8s.io/v1", "definition": "io.k8s.api.admissionregistration.v1.ValidatingWebhookConfiguration", "blurb": "Registers validating admission webhooks"},
    {"key": "validatingadmissionpolicy", "kind": "ValidatingAdmissionPolicy", "api_version": "admissionregistration.k8s.io/v1", "definition": "io.k8s.api.admissionregistration.v1.ValidatingAdmissionPolicy", "blurb": "Cluster-wide in-tree policy: CEL validations on admission requests"},
    {"key": "resourcequota", "kind": "ResourceQuota", "api_version": "v1", "definition": "io.k8s.api.core.v1.ResourceQuota", "blurb": "Hard limits on aggregate resource consumption per namespace"},
    {"key": "priorityclass", "kind": "PriorityClass", "api_version": "scheduling.k8s.io/v1", "definition": "io.k8s.api.scheduling.v1.PriorityClass", "blurb": "Maps a priority value to a class name for pod scheduling"},
    {"key": "ingressclass", "kind": "IngressClass", "api_version": "networking.k8s.io/v1", "definition": "io.k8s.api.networking.v1.IngressClass", "blurb": "The class of controller implementing an Ingress"},
    {"key": "runtimeclass", "kind": "RuntimeClass", "api_version": "node.k8s.io/v1", "definition": "io.k8s.api.node.v1.RuntimeClass", "blurb": "Selects the container runtime configuration for a pod"},
    {"key": "service", "kind": "Service", "api_version": "v1", "definition": "io.k8s.api.core.v1.Service", "blurb": "Stable virtual IP/DNS exposing a set of pods"},
    {"key": "endpoints", "kind": "Endpoints", "api_version": "v1", "definition": "io.k8s.api.core.v1.Endpoints", "blurb": "Legacy addresses backing a Service (superseded by EndpointSlice)"},
    {"key": "endpointslice", "kind": "EndpointSlice", "api_version": "discovery.k8s.io/v1", "definition": "io.k8s.api.discovery.v1.EndpointSlice", "blurb": "Scalable list of network endpoints backing a Service"},
    {"key": "lease", "kind": "Lease", "api_version": "coordination.k8s.io/v1", "definition": "io.k8s.api.coordination.v1.Lease", "blurb": "Heartbeat/lock object for leader election and node lifecycle"},
    {"key": "apiservice", "kind": "APIService", "api_version": "apiregistration.k8s.io/v1", "definition": "io.k8s.kube-aggregator.pkg.apis.apiregistration.v1.APIService", "blurb": "Registers an aggregated API server under a group/version"},
    {"key": "csidriver", "kind": "CSIDriver", "api_version": "storage.k8s.io/v1", "definition": "io.k8s.api.storage.v1.CSIDriver", "blurb": "Cluster-wide registration of a CSI driver and its capabilities"},
    {"key": "csinode", "kind": "CSINode", "api_version": "storage.k8s.io/v1", "definition": "io.k8s.api.storage.v1.CSINode", "blurb": "Per-node CSI driver topology information"},
    {"key": "volumeattachment", "kind": "VolumeAttachment", "api_version": "storage.k8s.io/v1", "definition": "io.k8s.api.storage.v1.VolumeAttachment", "blurb": "Attaches a volume to a node via a CSI driver"},
    {"key": "horizontalpodautoscaler", "kind": "HorizontalPodAutoscaler", "api_version": "autoscaling/v2", "definition": "io.k8s.api.autoscaling.v2.HorizontalPodAutoscaler", "blurb": "Automatically scales a workload from observed metrics"},
    {"key": "resourceclaim", "kind": "ResourceClaim", "api_version": "resource.k8s.io/v1beta1", "definition": "io.k8s.api.resource.v1beta1.ResourceClaim", "blurb": "A workload's request for devices from a driver-allocated pool (DRA)"},
    {"key": "resourceclaimtemplate", "kind": "ResourceClaimTemplate", "api_version": "resource.k8s.io/v1beta1", "definition": "io.k8s.api.resource.v1beta1.ResourceClaimTemplate", "blurb": "Template for creating ResourceClaims alongside pods (DRA)"},
    {"key": "resourceslice", "kind": "ResourceSlice", "api_version": "resource.k8s.io/v1beta1", "definition": "io.k8s.api.resource.v1beta1.ResourceSlice", "blurb": "A driver's published inventory of allocatable devices (DRA)"},
    {"key": "deviceclass", "kind": "DeviceClass", "api_version": "resource.k8s.io/v1beta1", "definition": "io.k8s.api.resource.v1beta1.DeviceClass", "blurb": "Vendor-specific selectors and config for a class of devices (DRA)"},
    {"key": "storageversionmigration", "kind": "StorageVersionMigration", "api_version": "storagemigration.k8s.io/v1alpha1", "definition": "io.k8s.api.storagemigration.v1alpha1.StorageVersionMigration", "blurb": "Requests migration of stored objects to the latest storage version"},
    {"key": "mutatingadmissionpolicy", "kind": "MutatingAdmissionPolicy", "api_version": "admissionregistration.k8s.io/v1alpha1", "definition": "io.k8s.api.admissionregistration.v1alpha1.MutatingAdmissionPolicy", "blurb": "Cluster-wide in-tree policy: CEL mutations on admission requests"},
    {"key": "mutatingadmissionpolicybinding", "kind": "MutatingAdmissionPolicyBinding", "api_version": "admissionregistration.k8s.io/v1alpha1", "definition": "io.k8s.api.admissionregistration.v1alpha1.MutatingAdmissionPolicyBinding", "blurb": "Binds a MutatingAdmissionPolicy to matched resources with params"},
]

def _fetch(url: str) -> str:
    print(f"fetching {url}")
    with urllib.request.urlopen(url) as resp:
        return resp.read().decode("utf-8")


def split_bundle(text: str, out: str) -> int:
    chunks: List[str] = []
    cur: List[str] = []
    for line in text.split("\n"):
        if line == "---":
            chunks.append("\n".join(cur))
            cur = []
        else:
            cur.append(line)
    chunks.append("\n".join(cur))

    written = 0
    for chunk in chunks:
        trimmed = chunk.strip()
        if not trimmed:
            continue
        try:
            doc = yaml.safe_load(trimmed)
        except yaml.YAMLError:
            continue
        if not isinstance(doc, dict):
            continue
        if doc.get("kind") != "CustomResourceDefinition":
            continue
        name = doc.get("metadata", {}).get("name")
        if not isinstance(name, str) or "." not in name:
            continue
        plural, group = name.split(".", 1)
        dest = os.path.join(out, f"{group}_{plural}.yaml")
        body = trimmed + "\n"
        with open(dest, "w", encoding="utf-8") as fh:
            fh.write(body)
        print(f"  wrote {dest} ({len(body)} bytes)")
        written += 1
    return written


def bundled_filename(key: str) -> str:
    return f"native_{key}.yaml"


def _inline(v: Any, defs: Dict[str, Any], stack: List[str]) -> Any:
    if isinstance(v, dict):
        if "$ref" in v and isinstance(v["$ref"], str):
            r = v["$ref"]
            name = r.split("#/definitions/")[-1] if "#/definitions/" in r else r
            if name in stack:
                return {}
            defn = defs.get(name)
            if defn is None:
                raise ValueError(f"unknown definition {name}")
            stack.append(name)
            out = _inline(defn, defs, stack)
            stack.pop()
            return out
        # int-or-string normalization
        fmt = v.get("format")
        anyof = v.get("anyOf")
        is_int_or_string = (fmt == "int-or-string") or (
            isinstance(anyof, list)
            and len(anyof) == 2
            and any(a.get("type") == "integer" for a in anyof if isinstance(a, dict))
            and any(a.get("type") == "string" for a in anyof if isinstance(a, dict))
        )
        if is_int_or_string:
            m = {}
            m["x-kubernetes-int-or-string"] = True
            if "description" in v:
                m["description"] = v["description"]
            return m
        out = {}
        for k, val in v.items():
            out[k] = _inline(val, defs, stack)
        return out
    if isinstance(v, list):
        return [_inline(x, defs, stack) for x in v]
    return v


def extract(swagger: str, out: str) -> None:
    doc = json.loads(swagger)
    defs = doc.get("definitions")
    if not isinstance(defs, dict):
        raise ValueError("swagger.json has no definitions object")

    for k in NATIVE:
        defn = defs.get(k["definition"])
        if defn is None:
            raise ValueError(f"definition {k['definition']} not found")
        stack = [k["definition"]]
        root = _inline(defn, defs, stack)

        properties = {}
        props = root.get("properties") if isinstance(root, dict) else None
        if isinstance(props, dict):
            for name, node in props.items():
                if name in ("apiVersion", "kind", "metadata", "status"):
                    continue
                properties[name] = node
        if not properties:
            raise ValueError(f"{k['kind']} has no editable root fields")

        api_version = k["api_version"]
        if "/" in api_version:
            group, version = api_version.rsplit("/", 1)
        else:
            group, version = "", api_version

        crd = {
            "apiVersion": "apiextensions.k8s.io/v1",
            "kind": "CustomResourceDefinition",
            "spec": {
                "group": group,
                "names": {"kind": k["kind"]},
                "versions": [{
                    "name": version,
                    "schema": {"openAPIV3Schema": {
                        "description": root.get("description", "") if isinstance(root, dict) else "",
                        "properties": properties,
                        "required": root.get("required", []) if isinstance(root, dict) else [],
                    }},
                }],
            },
        }
        yaml_text = yaml.safe_dump(crd, sort_keys=False, default_flow_style=False)
        dest = os.path.join(out, bundled_filename(k["key"]))
        with open(dest, "w", encoding="utf-8") as fh:
            fh.write(yaml_text)
        print(f"  wrote {dest} ({len(yaml_text)} bytes)")


def run(out: str) -> None:
    os.makedirs(out, exist_ok=True)
    for url, name in FILES:
        body = _fetch(url)
        dest = os.path.join(out, name)
        with open(dest, "w", encoding="utf-8") as fh:
            fh.write(body)
        print(f"  wrote {dest} ({len(body)} bytes)")
    for url in BUNDLES:
        body = _fetch(url)
        split_bundle(body, out)
    print(f"fetching {SWAGGER_URL}")
    swagger = _fetch(SWAGGER_URL)
    extract(swagger, out)
    print("\nDone. Rebuild the package to pick up the refreshed schemas.")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="src/bundled")
    args = ap.parse_args()
    run(args.out)
