"""Unit tests for crdforge_py.clitools and the non-kubectl command builders."""
from __future__ import annotations

import unittest

from crdforge_py import clitools
from crdforge_py import kubectl as k
from crdforge_py.keys import ENTER, ESC, TAB

from tests.base import BaseCase


CUSTOM_ACTIONS = {
    "cilium": ("custom", "status --wait", "cilium status --wait"),
    "vault": ("custom", "status", "vault status"),
    "cnpg": ("custom", "status pg", "kubectl cnpg status pg"),
    "argo": ("custom_argocd", "app list", "argocd app list"),
    "longhorn": ("custom", "version", "longhornctl version"),
    "velero": ("custom", "version", "velero version"),
    "ctr": ("custom", "images list", "ctr images list"),
    "crictl": ("custom", "version", "crictl version"),
    "etcdctl": ("custom", "version", "etcdctl version"),
    "helm": ("custom", "version", "helm version"),
}


class SpecTests(unittest.TestCase):
    def test_tool_keys_and_metadata(self):
        self.assertEqual(clitools.TOOL_KEYS,
                         ["kubectl", "cilium", "vault", "cnpg", "argo",
                          "longhorn", "velero", "ctr", "crictl", "etcdctl", "helm",
                          "kind", "jq", "yq", "kubeadm"])
        for key in clitools.TOOL_KEYS:
            meta = clitools.TOOL_META[key]
            self.assertTrue(meta["label"])
            self.assertTrue(meta["command"])
            self.assertTrue(meta["blurb"])
            self.assertTrue(meta["search"])
            self.assertTrue(clitools.tool_title(key))

    def test_specs_define_actions_pipelines_and_flags(self):
        for tool in ("cilium", "vault", "cnpg", "argo", "longhorn", "velero", "ctr", "crictl", "etcdctl", "helm", "kind", "jq", "yq", "kubeadm"):
            spec = clitools.SPECS[tool]
            self.assertTrue(spec.actions)
            for action in spec.actions:
                pipeline = spec.pipeline_for(action.action)
                self.assertEqual(pipeline[0], "action")
                self.assertEqual(pipeline[-1], "review")
                defs = spec.flags_by_action[action.action]
                for d in defs:
                    self.assertIn(d.kind.ty, ("toggle", "text", "choice"))
                state = clitools.make_state(tool)
                state.pick_action(action.action)
                self.assertEqual(state.stage, pipeline[1])
                self.assertTrue(k.command_text(state))
                self.assertIsInstance(k.warnings(state), list)

    def test_custom_actions_use_custom_pipeline(self):
        for tool, (action, _tail, _cmd) in CUSTOM_ACTIONS.items():
            spec = clitools.SPECS[tool]
            self.assertEqual(spec.pipeline_for(action), ["action", "custom", "review"])
            self.assertIn("custom", "".join(spec.pipeline_for(action)))
        self.assertEqual(
            clitools.SPECS["argo"].pipeline_for("custom_rollouts"),
            ["action", "custom", "review"])

    def test_make_state_unknown_and_titles(self):
        with self.assertRaises(ValueError):
            clitools.make_state("nope")
        self.assertEqual(clitools.tool_title("kubectl"), "kubectl command builder")
        self.assertEqual(clitools.tool_title("cilium"), "cilium command builder")
        self.assertEqual(clitools.tool_title("argo"), "argo command builder")
        state = clitools.make_state("vault")
        self.assertIsNone(state.action)
        self.assertEqual(state.stage, "action")
        self.assertTrue(state.tool_title().startswith("vault"))


class CommandTests(unittest.TestCase):
    def _state(self, tool, action, **flags):
        state = clitools.make_state(tool)
        state.pick_action(action)
        for key, value in flags.items():
            state.set_flag(key, value)
        return state

    def test_cilium_commands(self):
        s = self._state("cilium", "status", verbose=k._bool(True),
                        output=k._choice_val("json"))
        self.assertEqual(k.command_text(s), "cilium status --verbose -o json")
        s = self._state("cilium", "endpoint_get", id=k._flag_text("123"),
                        output=k._choice_val("json"))
        self.assertEqual(k.command_text(s), "cilium endpoint get 123 -o json")
        s = self._state("cilium", "policy_trace", src=k._flag_text("10.0.0.1"),
                        dst=k._flag_text("10.0.0.2"), dport=k._flag_text("80"),
                        protocol=k._choice_val("tcp"))
        self.assertEqual(
            k.command_text(s),
            "cilium policy trace 10.0.0.1 10.0.0.2 --dport 80 --protocol tcp")

    def test_vault_commands(self):
        s = self._state("vault", "kv_get", path=k._flag_text("secret/app"),
                        field=k._flag_text("password"),
                        address=k._flag_text("https://vault:8200"),
                        format=k._choice_val("json"))
        self.assertEqual(
            k.command_text(s),
            "vault kv get secret/app -address=https://vault:8200 "
            "-format=json -field=password")
        s = self._state("vault", "kv_put", path=k._flag_text("secret/app"),
                        data=k._flag_text("user=alice password=secret"))
        self.assertEqual(k.command_text(s),
                         "vault kv put secret/app user=alice password=secret")
        s = self._state("vault", "status", tls_skip_verify=k._bool(True))
        self.assertEqual(k.command_text(s), "vault status -tls-skip-verify")

    def test_cnpg_commands_use_kubectl_binary(self):
        s = self._state("cnpg", "status", cluster=k._flag_text("pg-main"),
                        namespace=k._flag_text("prod"), tree=k._bool(True))
        self.assertEqual(s.binary_for(s.action), "kubectl")
        self.assertEqual(k.command_text(s),
                         "kubectl cnpg status pg-main -n prod -t")
        s = self._state("cnpg", "restore", cluster=k._flag_text("pg-main"),
                        backup=k._flag_text("nightly"))
        self.assertEqual(k.command_text(s),
                         "kubectl cnpg restore pg-main --backup nightly")

    def test_longhorn_and_velero_commands(self):
        s = self._state("longhorn", "diagnose", namespace=k._flag_text("longhorn-system"))
        self.assertEqual(k.command_text(s),
                         "longhornctl diagnose --namespace longhorn-system")
        s = self._state("longhorn", "version")
        self.assertEqual(k.command_text(s), "longhornctl version")
        s = self._state("velero", "backup_create",
                        from_schedule=k._flag_text("daily"))
        self.assertEqual(k.command_text(s),
                         "velero backup create --from-schedule daily")

    def test_ctr_commands(self):
        s = self._state("ctr", "images_pull", ref=k._flag_text("nginx:latest"),
                        namespace=k._flag_text("k8s.io"))
        self.assertEqual(k.command_text(s),
                         "ctr images pull nginx:latest --namespace k8s.io")
        s = self._state("ctr", "run", image=k._flag_text("nginx:latest"),
                        container=k._flag_text("web"), rm=k._bool(True))
        self.assertEqual(k.command_text(s),
                         "ctr run nginx:latest web --rm")

    def test_etcdctl_commands(self):
        s = self._state("etcdctl", "get", key=k._flag_text("/registry/pods"),
                        prefix=k._bool(True), endpoints=k._flag_text("https://10.0.0.11:2379"),
                        write_out=k._choice_val("table"))
        self.assertEqual(k.command_text(s),
                         "etcdctl get /registry/pods --endpoints=https://10.0.0.11:2379 --prefix -w=table")
        s = self._state("etcdctl", "member_add",
                        peer_urls=k._flag_text("https://10.0.0.14:2380"))
        self.assertEqual(k.command_text(s),
                         "etcdctl member add https://10.0.0.14:2380")

    def test_helm_commands(self):
        s = self._state("helm", "upgrade", release=k._flag_text("web"),
                        chart=k._flag_text("bitnami/nginx"), namespace=k._flag_text("prod"),
                        wait=k._bool(True), kube_context=k._flag_text("kind-dev"))
        self.assertEqual(k.command_text(s),
                         "helm upgrade web bitnami/nginx --kube-context=kind-dev -n prod --install --wait")
        s = self._state("helm", "repo_add", name=k._flag_text("bitnami"),
                        url=k._flag_text("https://charts.bitnami.com/bitnami"))
        self.assertEqual(k.command_text(s),
                         "helm repo add bitnami https://charts.bitnami.com/bitnami")

    def test_argo_cd_and_rollouts_commands(self):
        s = self._state("argo", "app_sync", app=k._flag_text("myapp"),
                        prune=k._bool(True))
        self.assertEqual(s.binary_for(s.action), "argocd")
        self.assertEqual(k.command_text(s), "argocd app sync myapp --prune")
        s = self._state("argo", "rollouts_promote",
                        rollout=k._flag_text("my-roll"), full=k._bool(True))
        self.assertEqual(s.binary_for(s.action), "kubectl")
        self.assertEqual(s.action_word(s.action), "argo rollouts promote")
        self.assertEqual(k.command_text(s),
                         "kubectl argo rollouts promote my-roll --full")
        s = self._state("argo", "rollouts_set_image",
                        rollout=k._flag_text("my-roll"),
                        image=k._flag_text("web=nginx:1.25"))
        self.assertEqual(
            k.command_text(s),
            "kubectl argo rollouts set image my-roll web=nginx:1.25")

    def test_required_flag_warnings(self):
        cases = [
            ("cilium", "endpoint_get", "id is required"),
            ("cilium", "policy_trace", "src is required"),
            ("cilium", "policy_trace", "dst is required"),
            ("vault", "kv_get", "path is required"),
            ("vault", "kv_put", "key=value… is required"),
            ("vault", "kv_rollback", "version is required"),
            ("cnpg", "restore", "cluster is required"),
            ("cnpg", "restore", "backup is required"),
            ("argo", "login", "server is required"),
            ("argo", "app_create", "app is required"),
            ("argo", "app_create", "--repo is required"),
            ("argo", "rollouts_get", "rollout is required"),
            ("argo", "rollouts_set_image", "image is required"),
            ("etcdctl", "put", "key is required"),
            ("etcdctl", "snapshot_save", "filename is required"),
            ("helm", "install", "release is required"),
            ("helm", "upgrade", "chart is required"),
        ]
        for tool, action, needle in cases:
            with self.subTest(tool=tool, action=action, needle=needle):
                state = clitools.make_state(tool)
                state.pick_action(action)
                warnings = k.warnings(state)
                matches = [w for w in warnings if needle in w]
                self.assertTrue(matches, (warnings, needle))
                self.assertIn("is required —", matches[0])

    def test_warnings_clear_after_required_flags_set(self):
        s = self._state("cilium", "policy_trace", src=k._flag_text("10.0.0.1"),
                        dst=k._flag_text("10.0.0.2"))
        self.assertEqual(k.warnings(s), [])
        s = self._state("argo", "app_create", app=k._flag_text("myapp"),
                        repo=k._flag_text("https://example.com/repo.git"))
        self.assertEqual(k.warnings(s), [])

    def test_custom_flow_and_commands(self):
        for tool, (action, tail, expected) in CUSTOM_ACTIONS.items():
            with self.subTest(tool=tool):
                state = clitools.make_state(tool)
                state.pick_action(action)
                self.assertEqual(state.stage, "custom")
                state.on_key(ENTER)
                self.assertIsNotNone(state.error)
                self.assertIn("type the command tail", state.error)
                state.on_key(ESC)
                self.assertEqual(state.stage, "action")
                state.pick_action(action)
                state.on_key(ENTER)
                for ch in tail:
                    state.on_key(ch)
                state.on_key(ENTER)
                self.assertEqual(state.stage, "review")
                self.assertEqual(k.command_text(state), expected)
                self.assertEqual(k.command_text_live(state), expected)

    def test_argo_rollouts_custom_flow(self):
        state = clitools.make_state("argo")
        state.pick_action("custom_rollouts")
        state.enter_stage("custom")
        for ch in "argo rollouts status my-roll":
            state.on_key(ch)
        state.on_key(ENTER)
        self.assertEqual(state.stage, "review")
        self.assertEqual(k.command_text(state),
                         "kubectl argo rollouts status my-roll")


class FlowTests(BaseCase):
    def test_cilium_linear_flow_and_review_outcome(self):
        state = clitools.make_state("cilium")
        state.sub_sel = next(i for i, a in enumerate(state.actions())
                             if a.action == "status")
        state.on_key(ENTER)
        self.assertEqual(state.action, "status")
        self.assertEqual(state.stage, "flags")
        state.on_key(TAB)
        self.assertEqual(state.stage, "extra")
        state.on_key(ENTER)
        self.assertEqual(state.stage, "review")
        self.assertEqual(state.on_key("c"), ("copy", "cilium status"))
        self.assertEqual(state.on_key("q"), ("menu",))

    def test_vault_required_flag_editing_flow(self):
        state = clitools.make_state("vault")
        state.pick_action("kv_get")
        self.assertEqual(state.stage, "flags")
        defs = state.flags_for_action("kv_get")
        path_i = next(i for i, d in enumerate(defs) if d.id == "path")
        state.flag_sel = path_i
        state.on_key(ENTER)
        self.assertEqual(state.stage, ("flag_value", path_i))
        for ch in "secret/app":
            state.on_key(ch)
        state.on_key(ENTER)
        self.assertEqual(state.stage, "flags")
        self.assertEqual(k.command_text(state), "vault kv get secret/app")
        self.assertEqual(k.warnings(state), [])

    def test_argo_custom_enter_reaches_review_with_keys(self):
        state = clitools.make_state("argo")
        state.pick_action("custom_argocd")
        for ch in "app list":
            state.on_key(ch)
        state.on_key(ENTER)
        self.assertEqual(state.stage, "review")
        self.assertEqual(k.command_text(state), "argocd app list")

    def test_cnpg_flow_uses_generic_tool_title_and_hint(self):
        state = clitools.make_state("cnpg")
        state.pick_action("backup")
        self.assertIn("kubectl cnpg backup", k.command_text(state))
        self.assertIn("set or toggle", state.stage_hint())
        self.assertEqual(state.tool_title(), "cnpg command builder")


if __name__ == "__main__":
    unittest.main()
