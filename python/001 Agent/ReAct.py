"""
ReAct 模式（Reasoning + Acting）详解
=================================================================

ReAct（Reasoning + Acting）是构建 AI Agent 最经典的模式。

核心循环（数据闭环）：
  1. build_prompt(question, previous_steps)  ← 把问题 + 已执行的历史步骤拼成 Prompt
  2. LLM 推理（输出 Thought + Action，或 Thought + Final Answer）
  3. 解析输出：
     - 如果是 Final Answer → 结束循环，返回答案
     - 如果是 Action       → 执行工具拿到 Observation，存入 steps，回到第 1 步！

前端类比：
  就像 Redux / 状态机循环 —— `result.steps` 是 state，每次工具返回的 `Observation`
  追加进 state 后，重新渲染出新的 Prompt 发给 LLM，直到触发结束条件。

对比其他模式：
- ReAct: 推理和行动交替进行（看一步走一步，最灵活）
- Plan-and-Execute: 先做完整计划，再逐步执行
- ReWOO: 先规划所有工具调用，然后批量执行
"""

import json
import re
from typing import Callable, Optional
from dataclasses import dataclass, field

# ======================== 1. ReAct 模式的形式化定义 ========================

@dataclass
class ReActStep:
    """ReAct循环的一步"""
    thought: str        # 思考： 分析当前状态
    action: str         # 行动： 工具名称
    action_input: dict  # 行动输入：工具参数
    observation: str    # 观察： 工具返回结果
    prompt_snapshot: str = ""  # 本轮实际发给 LLM 的 Prompt（方便教学观察）

@dataclass
class ReActResult:
    """ReAct 循环的最终结果"""
    question: str
    step: list[ReActStep] = field(default_factory=list)
    final_answer: str = ""
    final_answer: str = ""
# ======================== 2. ReAct 循环实现 ========================

class ReActAgent:
    """ReAct 模式的 Agent 实现

    完整打通：build_prompt → LLM 输出 ReAct 文本 → 解析文本 → 执行工具 → 追加 step → 下一轮 build_prompt
    """

    def __init__(self, tools: dict[str, dict], llm_callable: Optional[Callable[[str], str]] = None):
        """
        Args:
            tools: 工具字典，格式为 {工具名: {"description": 描述, "handler": 函数}}
            llm_callable: 可选的真实 LLM 调用函数 (prompt: str) -> str；不传则使用内置离线模拟
        """
        self.tools = tools
        self.llm_callable = llm_callable or self._simulate_llm
    
    def build_prompt(self, question: str, previous_steps: Optional[list[ReActStep]] = None) -> str:
        """构建发给 LLM 的 ReAct Prompt

        注意观察 previous_steps 的变化：
        - 第 1 轮：previous_steps 为空列表 []，Prompt 末尾只有 Question
        - 第 2 轮：previous_steps 包含第 1 步，Prompt 末尾会带上第 1 步的 Thought/Action/Observation
        """
        tool_descriptions = "\n".join([
            f"- {name}: {tool['description']}"
            for name, tool in self.tools.items()
        ])

        # 将已执行的历史步骤拼接成标准 ReAct 轨迹文本
        history = []
        if previous_steps:
            for step in previous_steps:
                history.append(f"Thought: {step.thought}")
                history_lines.append(f"Action: {step.action}")
                history_lines.append(f"Action Input: {json.dumps(step.action_input, ensure_ascii=False)}")
                history_lines.append(f"Observation: {step.observation}")

        history_text = "\n",join(history)
        # 如果有历史步骤，补一个换行让格式更整洁
        if history_text:
            history_text = "\n" + history_text


        prompt = f"""你是一个智能助手，可以使用以下工具：

            {tool_descriptions}

            请使用以下格式回答问题：

            Question: 用户的问题
            Thought: 分析问题，决定下一步
            Action: 工具名称（必须是 [{', '.join(self.tools.keys())}] 之一）
            Action Input: 工具的 JSON 格式参数
            Observation: 工具返回的结果（由系统填入）
            ...（这个 Thought/Action/Action Input/Observation 可以重复）
            Thought: 我现在知道最终答案了
            Final Answer: 最终答案

            注意：
            - 每次只执行一个 Action
            - 工具之间可以组合使用
            - 如果不需要工具，直接给出 Final Answer

            
            Question: {question}{history_text}
        """
        return prompt

    def parse_llm_output(self, llm_output: str) -> dict:
        """解析 LLM 返回的 ReAct 格式文本

        可能解析出两种结果：
        1. {"type": "final_answer", "thought": ..., "content": ...}
        2. {"type": "action", "thought": ..., "action": ..., "action_input": ...}
        """
        thought_match = re.search(r"Thought:\s*(.+)", llm_output)
        thought = thought_match.group(1).strip() if thought_match else ""

        # 1. 检查是否已经得出最终答案
        if "Final Answer:" in llm_output:
            answer = llm_output.split("Final Answer:", 1)[1].strip()
            return {
                "type": "final_answer",
                "thought": thought,
                "content": answer,
            }

        # 2. 否则解析 Action 和 Action Input
        action_match = re.search(r"Action:\s*(.+)", llm_output)
        input_match = re.search(r"Action Input:\s*(.+)", llm_output)

        if not action_match:
            # 兜底：如果模型没按格式输出，直接把全文当作回答
            return {
                "type": "final_answer",
                "thought": thought,
                "content": llm_output.strip(),
            }
        
        action = action_match.group(1).split
        raw_input = input_match.group(1).strip() if input_match else "{}"
        try:
            action_input = json.loads(raw_input)
        except json.JSONDecodeError:
            action_input = {"query": raw_input}
        
        return {
            "type": "action",
            "thought": thought,
            "action": action,
            "action_input": action_input,
        }


    def run_sync(self, question: str, max_steps: int = 5) -> ReActResult:
        """同步运行 ReAct Agent（演示用，用规则匹配模拟 LLM 决策）"""
        result = ReActResult(question=question)

        for _ in range(max_steps):
            # 【第 1 步：读历史拼 Prompt】
            # 把 result.steps 传给 previous_steps（第 1 轮是 []，后面每轮不断变长）
            prompt = self.build_prompt(question, previous_steps=result.steps)

            # 【第 2 步：调用 LLM 推理】
            llm_raw_output = self.llm_callable(prompt)

            # 【第 3 步：解析 LLM 输出】
            decision = self.parse_llm_output(llm_raw_output)

            # 分支 A：LLM 认为信息足够，给出 Final Answer，结束循环
            if decision["type"] == "final_answer":
                result.final_thought = decision["thought"]
                result.final_answer = decision["content"]
                break
            
            # 分支 B：LLM 决定调用工具
            tool_name = decision["action"]
            tool_input = decision["action_input"]
                
            # 【第 4 步：执行工具拿到 Observation】
            if tool_name in self.tools:
                try:
                    observation = self.tools[tool_name]["handler"](**tool_input)
                except Exception as e:
                    observation = f"工具执行出错: {e}"
            else:
                observation = f"错误：未知工具{tool_name}"

            # 【第 5 步：存历史】打包成 ReActStep 追加进 result.steps，供下一轮 build_prompt 使用！
            step = ReActStep(
                thought=decision.get("thought", ""),
                action=tool_name,
                action_input=tool_input,
                observation=str(observation),
                prompt_snapshot=prompt,
            )
            result.steps.append(step)

        if not result.final_answer:
            result.final_answer = "无法在限制步骤内回答问题"
        return result


def demo_react_in_action():
    """演示 ReAct Agent 处理单步、多步工具协作及免工具查询"""


    # 定义工具
    def get_weather(city: str) -> str:
        weather = {"北京": "25°C 晴天", "上海": "30°C 多云", "深圳": "28°C 阵雨"}
        return weather.get(city, "暂无该城市天气数据")

    def calculator(expression: str) -> str:
        import math
        try:
            result = eval(expression, {"__builtins__": {}}, {"sqrt": math.sqrt})
            return str(result)
        except Exception as e:
            return str(e)
        
    def search(query: str) -> str:
        return f"关于'{query}'，这是模拟的搜索结果：内容非常丰富..."

    tools = {
        "get_weather": {"description": "获取指定城市天气，参数: {\"city\": \"城市名\"}", "handler": get_weather},
        "calculator": {"description": "执行数学表达式计算，参数: {\"expression\": \"算式\"}", "handler": calculator},
        "search": {"description": "搜索互联网最新信息，参数: {\"query\": \"关键词\"}", "handler": search},
    }


    agent = ReActAgent(tools)
    
    # 测试需要多工具协作的问题
    complex_queries = [
        "北京和上海今天哪个城市更热？",   # 演示：2 轮工具调用 + 第 3 轮汇总回答
        "帮我算一下 156 * 23 + 789",     # 演示：1 轮工具调用 + 第 2 轮回答
        "搜索一下 Python 的最新动态",    # 演示：1 轮搜索工具 + 第 2 轮回答
        "你好！",                        # 演示：0 次工具调用，直接 Final Answer
    ]

    for idx, query in enumerate(complex_queries):
        print(f"\n{'=' * 65}")
        print(f"👤 问题 {idx + 1}: {query}")
        print("=" * 65)

        result = agent.run_sync(query)

        for i, step in enumerate(result.steps):
            print(f"\n--- 第 {i + 1} 轮工具调用 ---")
            # 重点展示第 1 个问题里，Prompt 是如何随着 previous_steps 增长的
            if idx == 0:
                tail = "Question:" + step.prompt_snapshot.rsplit("Question:", 1)[-1]
                print(f"📄 [本轮发给 LLM 的 Prompt 尾部 (previous_steps 长度={i})]:")
                for line in tail.strip().splitlines():
                    print(f"   | {line}")
            print(f"💭 Thought     : {step.thought}")
            print(f"🔧 Action      : {step.action}({json.dumps(step.action_input, ensure_ascii=False)})")
            print(f"👁️ Observation : {step.observation}")

        # 展示对问题一最后一轮（得出 Final Answer 那一轮）发给 LLM 的 Prompt 尾部
        if idx == 0 and result.steps:
            final_prompt = agent.build_prompt(query, previous_steps=result.steps)
            tail = "Question:" + final_prompt.rsplit("Question:", 1)[-1]
            print(f"\n--- 第 {len(result.steps) + 1} 轮最终汇总 ---")
            print(f"📄 [本轮发给 LLM 的 Prompt 尾部 (previous_steps 长度={len(result.steps)})]:")
            for line in tail.strip().splitlines():
                print(f"   | {line}")

        print(f"\n💭 Final Thought: {result.final_thought}")
        print(f"🎯 Final Answer : {result.final_answer}")





if __name__ == "__main__":
    demo_react_in_action()