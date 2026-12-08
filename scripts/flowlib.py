"""Kleine bouwstenen om Power Automate-flowdefinities (Logic Apps WDL) als Python-dicts op te bouwen.

Elke `Seq` is een reeks acties waarvan de volgorde (runAfter) automatisch wordt gezet.
"""
from collections import OrderedDict

SP_API = "/providers/Microsoft.PowerApps/apis/shared_sharepointonline"
O365_API = "/providers/Microsoft.PowerApps/apis/shared_office365"
CDS_API = "/providers/Microsoft.PowerApps/apis/shared_commondataserviceforapps"

SITE = "@outputs('Config')?['siteUrl']"
H_GET = {"Accept": "application/json;odata=nometadata"}
H_POST = {"Accept": "application/json;odata=nometadata", "Content-Type": "application/json;odata=verbose"}
H_MERGE = dict(H_POST, **{"IF-MATCH": "*", "X-HTTP-Method": "MERGE"})


class Seq:
    def __init__(self):
        self.actions = OrderedDict()
        self._last = None

    def add(self, name, action, after=None, status=None):
        """after: None = vorige actie; '' = geen runAfter (eerste in scope); str of dict = expliciet."""
        if after is None:
            after = self._last
        if isinstance(after, dict):
            action["runAfter"] = after
        elif after:
            action["runAfter"] = {after: status or ["Succeeded"]}
        else:
            action["runAfter"] = {}
        assert name not in self.actions, name
        self.actions[name] = action
        self._last = name
        return name

    @property
    def last(self):
        return self._last


def compose(inputs):
    return {"type": "Compose", "inputs": inputs}


def init_var(name, typ, value):
    return {"type": "InitializeVariable", "inputs": {"variables": [{"name": name, "type": typ, "value": value}]}}


def set_var(name, value):
    return {"type": "SetVariable", "inputs": {"name": name, "value": value}}


def incr(name, value=1):
    return {"type": "IncrementVariable", "inputs": {"name": name, "value": value}}


def append(name, value):
    return {"type": "AppendToArrayVariable", "inputs": {"name": name, "value": value}}


def sp(method, uri, body=None, headers=None):
    params = {
        "dataset": SITE,
        "parameters/method": method,
        "parameters/uri": uri,
        "parameters/headers": headers or (H_GET if method == "GET" else H_POST),
    }
    if body is not None:
        params["parameters/body"] = body
    return {
        "type": "OpenApiConnection",
        "inputs": {
            "host": {"connectionName": "shared_sharepointonline", "operationId": "HttpRequest", "apiId": SP_API},
            "parameters": params,
            "authentication": "@parameters('$authentication')",
        },
    }


def mail(to, subject, body, importance="Normal"):
    return {
        "type": "OpenApiConnection",
        "inputs": {
            "host": {"connectionName": "shared_office365", "operationId": "SendEmailV2", "apiId": O365_API},
            "parameters": {
                "emailMessage/To": to,
                "emailMessage/Subject": subject,
                "emailMessage/Body": body,
                "emailMessage/Importance": importance,
            },
            "authentication": "@parameters('$authentication')",
        },
    }


def run_prompt(prompt_id_expr, inputs):
    params = {"recordId": prompt_id_expr}
    for k, v in inputs.items():
        params[f"item/requestv2/{k}"] = v
    return {
        "type": "OpenApiConnection",
        "inputs": {
            "host": {"connectionName": "shared_commondataserviceforapps", "operationId": "aibuilderpredict_customprompt", "apiId": CDS_API},
            "parameters": params,
            "authentication": "@parameters('$authentication')",
        },
    }


def foreach(items, seq, concurrency=1):
    a = {"type": "Foreach", "foreach": items, "actions": seq.actions}
    if concurrency:
        a["runtimeConfiguration"] = {"concurrency": {"repetitions": concurrency}}
    return a


def cond(expression, yes, no=None):
    a = {"type": "If", "expression": expression, "actions": yes.actions}
    if no is not None:
        a["else"] = {"actions": no.actions}
    return a


def scope(seq):
    return {"type": "Scope", "actions": seq.actions}


def terminate(status, message=None):
    props = {"runStatus": status}
    if message:
        props["runError"] = {"code": "CCM", "message": message}
    return {"type": "Terminate", "inputs": props}


def definition(triggers, actions):
    return {
        "$schema": "https://schema.management.azure.com/providers/Microsoft.Logic/schemas/2016-06-01/workflowdefinition.json#",
        "contentVersion": "1.0.0.0",
        "parameters": {
            "$connections": {"defaultValue": {}, "type": "Object"},
            "$authentication": {"defaultValue": {}, "type": "SecureObject"},
        },
        "triggers": triggers,
        "actions": actions,
    }


def flow_file(defn, conn_refs):
    """conn_refs: {'shared_sharepointonline': 'ccm_...logicalname', ...}"""
    refs = {}
    for api, logical in conn_refs.items():
        refs[api] = {
            "runtimeSource": "embedded",
            "connection": {"connectionReferenceLogicalName": logical},
            "api": {"name": api},
        }
    return {"properties": {"connectionReferences": refs, "definition": defn, "templateName": ""}, "schemaVersion": "1.0.0.0"}
