from __future__ import annotations

import tempfile
import unittest

import aws_cdk as cdk
from aws_cdk.assertions import Template

from infra.cdk.medstack_hybrid_stack import MedstackHybridStack


class LambdaRuntimeTest(unittest.TestCase):
    def test_generated_node_lambdas_use_node24(self) -> None:
        # リッチメニュー有効時の Provider も含め、CDK が後から生成する関数を検査する。
        for rich_menu_enabled in (False, True):
            with self.subTest(rich_menu_enabled=rich_menu_enabled), tempfile.TemporaryDirectory() as outdir:
                app = cdk.App(
                    outdir=outdir,
                    context={
                        "prefix": "runtime-test",
                        "app_secrets_name": "runtime-test/app-secrets" if rich_menu_enabled else "",
                        "liff_id": "test-liff-id" if rich_menu_enabled else "",
                    },
                )
                stack = MedstackHybridStack(
                    app,
                    "RuntimeTestStack",
                    env=cdk.Environment(account="111111111111", region="ap-northeast-1"),
                )
                functions = Template.from_stack(stack).find_resources("AWS::Lambda::Function")
                node_functions = {
                    name: resource["Properties"]["Runtime"]
                    for name, resource in functions.items()
                    if resource["Properties"]["Runtime"].startswith("nodejs")
                }
                self.assertEqual(len(node_functions), 2 if rich_menu_enabled else 1)
                self.assertEqual(set(node_functions.values()), {"nodejs24.x"}, node_functions)

                app_functions = {
                    resource["Properties"]["FunctionName"]: resource["Properties"]["Runtime"]
                    for resource in functions.values()
                    if "FunctionName" in resource["Properties"]
                }
                expected = {f"runtime-test-{name}": "python3.12" for name in (
                    "line-ingress", "line-worker", "ledger-api",
                )}
                if rich_menu_enabled:
                    expected["runtime-test-line-rich-menu"] = "python3.12"
                self.assertEqual(app_functions, expected)


if __name__ == "__main__":
    unittest.main()
