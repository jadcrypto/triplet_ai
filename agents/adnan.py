import json
from datetime import datetime
from llm_interface import get_llm

class Adnan:
    def __init__(self, model_alias="executioner-model"):
        self.llm = get_llm(model_alias)

    def verify_and_format(self, command, account_status, config_params=None, memory_context=""):
        cp = config_params or {}
        verification_prompt = """
        Current State:
        - Account Status: """ + json.dumps(account_status) + """
        - Trade Command: """ + json.dumps(command) + """
        - Memory Context: """ + str(memory_context) + """
        
        Note: MAGIC """ + str(cp.get("magic_number", 777888)) + """.
        Thresholds: Margin >""" + str(cp.get("margin_threshold", 200)) + """%, Spread <""" + str(cp.get("max_spread", 5000)) + """.
        
        IMPORTANT: Minimum lot size is 0.01.
        
        Respond ONLY in JSON:
        {
            "is_safe": boolean,
            "is_hedge_liquidation": boolean,
            "thought_process": "Safety logic check (numerical verification)",
            "comment": "Audit details",
            "learning_insight": "System insight"
        }
        """
        
        system_instructions = """
        You are the Technical Safety Auditor for an automated trading system.
        MANDATE: Verify numerical parameters meet safety thresholds.
        Minimum lot size: 0.01
        """
        
        response = self.llm.query(verification_prompt, system_instructions)
        try:
            if "{" in response and "}" in response:
                json_part = response[response.find("{"):response.rfind("}")+1]
                return json.loads(json_part)
            return json.loads(response)
        except:
            return {"is_safe": False, "comment": "Verification parse error"}
