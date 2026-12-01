"""
ReAct 模式（Reasoning + Acting）详解
=================================================================

ReAct（Reasoning + Acting）是构建 AI Agent 最经典的模式。

核心循环：
  Thought → Action → Observation → Thought → Action → ... → Final Answer

对比其他模式：
- ReAct: 推理和行动交替进行
- Plan-and-Execute: 先做完整计划，再逐步执行
- ReWOO: 先规划所有工具调用，然后批量执行
"""

import json
from typing import Any
from dataclasses import dataclass, field

# ======================== 1. ReAct 模式的形式化定义 ========================

"""
ReAct 循环的每一步都是以下格式：

Thought: 分析当前状态，决定下一步做什么
Action: 要执行的动作（调用工具）
Action Input: 工具的输入参数
Observation: 工具返回的结果
... (重复)
Thought: 我现在有足够的信息来回答
Final Answer: 最终答案

OpenAI 的 Function Calling 已经把 Action 和 Action Input 标准化了，
但理解 ReAct 模式有助于设计和调试复杂的 Agent 行为。
"""
# ======================== 2. ReAct 循环实现 ========================
@dataclass
class ReActStep:
    """ReAct循环的一步"""
    thought: str        # 思考： 分析当前状态
    action: str         # 行动： 工具名称
    action_input: dict  # 行动输入：工具参数
    observation: str    # 观察： 工具返回结果

@dataclass
class ReActResult:
    """ReAct 循环的最终结果"""
    question: str
    step: list[ReActStep] = field(default_factory=list)
    final_answer: str = ""
    total_token: int = 0

class ReActAgent:
    """ReAct 模式的 Agent 实现
    这是 Agent 最经典的模式，LangChain 的 AgentExecutor 就是这个思路。
    """

    def __init__(self, tools: dict):
        self.tools = tools
    
    def build_prompt(self, question: str, previous_steps: list[ReActStep] = None) -> str:
        """构建 ReAct Prompt"""
        tool_descriptions = "\n".join([
            f"- {name}: {tool['description']}"
            for name, tool in self.tools.items()
        ])
        # 构建历史步骤
        history = ""
        if previous_steps:
            for step in previous_steps:
                history += f"""
                    Thought: {step.thought}
                    Action: {step.action}
                    Action Input: {json.dumps(step.action_input, ensure_ascii=False)}
                    Observation: {step.observation}
                """
        
                prompt = f"""你是一个智能助手，可以使用以下工具：

            {tool_descriptions}

            请使用以下格式回答问题：

            Question: 用户的问题
            Thought: 分析问题，决定下一步
            Action: 工具名称（必须是上面列出的之一）
            Action Input: 工具的 JSON 格式参数
            Observation: 工具返回的结果（由系统填入）
            ...（这个 Thought/Action/Action Input/Observation 可以重复）
            Thought: 我现在知道最终答案了
            Final Answer: 最终答案

            注意：
            - 每次只执行一个 Action
            - 工具之间可以组合使用
            - 如果不需要工具，直接给出 Final Answer

            {history}
            Question: {question}
        """
        return prompt

    def run_sync(self, question: str, max_steps: int = 5) -> ReActResult:
        """同步运行 ReAct Agent（演示用，用规则匹配模拟 LLM 决策）"""
        result = ReActResult(question=question)

        for _ in range(max_steps):
            # 模拟 LLM 推理（实际应调用 API）
            decision = self._simulate_decision(question, result.max_steps)

            if decision["type"] == "final_answer":
                result.final_answer = decision["content"]
                break
            
            if decision["type"] == "action":
                tool_name = decision["action"]
                tool_input = decision["action_input"]
                
                # 执行工具
                if tool_name in self.tools:
                    observation = self.tools[tool_name]["handler"](**tool_input)
                else:
                    observation = f"错误：未知工具{tool_name}"

                step = ReActStep(
                    thought=decision.get("thought", ""),
                    action=tool_name,
                    action_input=tool_input,
                    observation=str(observation)
                )
                result.steps.append(step)

        if not result.final_answer:
            result.final_answer = "无法在限制步骤内回答问题"
        return result


def demo_react_in_action():
    """演示 ReAct Agent 处理复杂查询"""



if __name__ == "__main__":
    demo_react_in_action()