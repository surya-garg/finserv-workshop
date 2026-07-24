# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

from bedrock_agentcore.runtime import BedrockAgentCoreApp
import fraud_detection_agent

app = BedrockAgentCoreApp()

@app.entrypoint
def handler(payload):
    """AgentCore handler function"""
    prompt = payload.get('prompt', 'Analyze transactions for customer CUST-0001')
    return fraud_detection_agent.process_request(prompt)

if __name__ == "__main__":
    app.run()
