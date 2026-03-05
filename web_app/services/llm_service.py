# -*- coding: utf-8 -*-
"""
LLM分析服务

集成智谱AI API
"""
import os
import json
import time
from typing import List, Dict, Any
from zhipuai import ZhipuAI


class LLMServiceError(RuntimeError):
    """LLM 服务调用失败。"""


class LLMAnalyzer:
    """LLM分析器"""
    
    def __init__(self):
        api_key = os.getenv('ZHIPU_API_KEY')
        if not api_key:
            raise ValueError("请设置ZHIPU_API_KEY环境变量")
        
        self.client = ZhipuAI(api_key=api_key)
        self.model = os.getenv('ZHIPU_MODEL', 'glm-4.6v')
        self.max_retries = max(1, int(os.getenv('ZHIPU_MAX_RETRIES', '3')))
        self.retry_interval = max(0.2, float(os.getenv('ZHIPU_RETRY_INTERVAL', '1.0')))

    def _chat(self, prompt: str, *, temperature: float, max_tokens: int) -> str:
        """
        调用 LLM（带有限重试）。
        对 SSL EOF、超时、连接中断等网络抖动做重试，最终失败抛出异常。
        """
        last_error = None

        for attempt in range(1, self.max_retries + 1):
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                content = self._extract_response_content(response)
                if not content:
                    raise LLMServiceError("LLM返回内容为空")
                return content
            except Exception as exc:
                last_error = exc
                error_text = str(exc).lower()
                retryable_markers = (
                    'ssl',
                    'eof',
                    'timed out',
                    'timeout',
                    'connection',
                    'reset',
                    '502',
                    '503',
                    '504',
                )
                is_retryable = any(m in error_text for m in retryable_markers) or (
                    isinstance(exc, LLMServiceError) and "内容为空" in str(exc)
                )

                if attempt < self.max_retries and is_retryable:
                    time.sleep(self.retry_interval * attempt)
                    continue
                break

        raise LLMServiceError(f"LLM调用失败: {last_error}")

    @staticmethod
    def _extract_text_content(content: Any) -> str:
        """Extract readable text from mixed response content payloads."""
        if content is None:
            return ""
        if isinstance(content, str):
            return content.strip()
        if isinstance(content, dict):
            for key in ("text", "content", "answer", "output_text", "value"):
                value = content.get(key)
                if value:
                    text = LLMAnalyzer._extract_text_content(value)
                    if text:
                        return text
            return ""
        if isinstance(content, list):
            parts = []
            for item in content:
                text = LLMAnalyzer._extract_text_content(item)
                if text:
                    parts.append(text)
            return "\n".join(parts).strip()

        for attr in ("text", "content", "value"):
            value = getattr(content, attr, None)
            if value:
                text = LLMAnalyzer._extract_text_content(value)
                if text:
                    return text
        return str(content).strip()

    @staticmethod
    def _extract_response_content(response: Any) -> str:
        """Compat extraction for GLM SDK response object/dict variants."""
        if response is None:
            return ""

        choices = getattr(response, "choices", None)
        if choices is None and isinstance(response, dict):
            choices = response.get("choices")
        choices = choices or []

        if choices:
            first = choices[0]
            message = getattr(first, "message", None)
            if message is None and isinstance(first, dict):
                message = first.get("message")

            if message is not None:
                if isinstance(message, dict):
                    text = LLMAnalyzer._extract_text_content(message.get("content"))
                    if text:
                        return text
                    text = LLMAnalyzer._extract_text_content(message.get("reasoning_content"))
                    if text:
                        return text
                else:
                    text = LLMAnalyzer._extract_text_content(getattr(message, "content", None))
                    if text:
                        return text
                    text = LLMAnalyzer._extract_text_content(getattr(message, "reasoning_content", None))
                    if text:
                        return text

            if isinstance(first, dict):
                text = LLMAnalyzer._extract_text_content(first.get("content"))
                if text:
                    return text
            else:
                text = LLMAnalyzer._extract_text_content(getattr(first, "content", None))
                if text:
                    return text

        for attr in ("output_text", "content", "text"):
            text = LLMAnalyzer._extract_text_content(getattr(response, attr, None))
            if text:
                return text
        if isinstance(response, dict):
            for key in ("output_text", "content", "text"):
                text = LLMAnalyzer._extract_text_content(response.get(key))
                if text:
                    return text
        return ""
    
    def analyze_profit_trend(self, profit_data: List[Dict]) -> str:
        """
        分析利润趋势
        
        Args:
            profit_data: 利润数据列表
        
        Returns:
            分析结果文本
        """
        # 格式化数据
        data_str = self._format_profit_data(profit_data)
        
        prompt = f"""
你是一位专业的财务分析师。请分析以下跨境电商企业的利润数据：

{data_str}

请从以下几个角度进行分析：
1. **总体趋势**：利润是上升、下降还是波动？总体表现如何？
2. **关键变化点**：识别利润显著变化的时间点，分析可能的原因
3. **收入成本分析**：收入和成本的变化趋势如何？成本控制是否合理？
4. **风险提示**：是否存在潜在风险？需要关注哪些指标？
5. **改进建议**：针对当前状况，提出具体的改进建议

请用简洁专业的语言回答，每个部分不超过3-4句话。
"""
        
        return self._chat(prompt, temperature=0.7, max_tokens=1000)
    
    def detect_anomalies(self, transactions: List[Dict]) -> str:
        """
        异常交易检测
        
        Args:
            transactions: 交易数据列表
        
        Returns:
            检测结果文本
        """
        data_str = self._format_transactions(transactions)
        
        prompt = f"""
请分析以下交易记录，识别异常交易：

{data_str}

请标记以下类型的异常：
1. **异常金额**：金额过大或过小的交易
2. **异常频率**：短期内频繁发生的交易
3. **异常模式**：不符合正常业务模式的交易

请以JSON格式返回结果，格式如下：
{{
  "anomalies": [
    {{
      "type": "类型",
      "description": "描述",
      "value": "金额",
      "reason": "原因"
    }}
  ],
  "summary": "总体评估"
}}
"""
        
        return self._chat(prompt, temperature=0.3, max_tokens=1000)
    
    def generate_monthly_report(self, summary_data: Dict) -> str:
        """
        生成月度分析报告
        
        Args:
            summary_data: 汇总数据
        
        Returns:
            报告文本（Markdown格式）
        """
        data_str = self._format_summary(summary_data)
        
        prompt = f"""
请根据以下数据生成一份专业的月度财务分析报告：

{data_str}

报告应包含以下部分：

# [月份] 月度财务分析报告

## 1. 总体经营情况概述
（简要说明本月经营状况）

## 2. 收入分析
- 按平台分析收入构成
- 主要收入来源店铺
- 收入增长情况

## 3. 成本分析
- 按仓库分析成本构成
- 主要成本项目
- 成本控制建议

## 4. 利润分析
- 毛利率分析
- 净利润分析
- 利润率变化趋势

## 5. 风险提示
（指出潜在风险点）

## 6. 优化建议
（提出具体改进措施）

请用专业的财务语言撰写，数据准确，分析深入。
"""
        
        return self._chat(prompt, temperature=0.7, max_tokens=2000)
    
    def smart_qa(self, question: str, context_data: Dict) -> str:
        """
        智能问答
        
        Args:
            question: 用户问题
            context_data: 上下文数据
        
        Returns:
            回答文本
        """
        context_str = self._format_context(context_data)
        
        prompt = f"""
用户问题：{question}

相关数据：
{context_str}

请基于提供的数据回答用户问题。要求：
1. 回答准确，基于数据事实
2. 语言简洁明了
3. 如果数据不足，请明确说明
4. 如果问题不明确，请引导用户补充信息

请直接回答，不要重复问题。
"""
        
        return self._chat(prompt, temperature=0.7, max_tokens=500)
    
    def _format_profit_data(self, data: List[Dict]) -> str:
        """格式化利润数据"""
        lines = ["月份 | 币种 | 收入 | 成本 | 利润 | 利润率"]
        lines.append("-" * 60)
        
        for item in data:
            month = item.get('year_month', 'N/A')
            currency = item.get('currency', 'N/A')
            revenue = item.get('total_revenue', 0)
            cost = item.get('total_cost', 0)
            profit = item.get('profit', 0)
            margin = item.get('profit_margin', 0)
            
            lines.append(
                f"{month} | {currency} | {revenue:,.2f} | {cost:,.2f} | {profit:,.2f} | {margin:.2f}%"
            )
        
        return "\n".join(lines)
    
    def _format_transactions(self, data: List[Dict]) -> str:
        """格式化交易数据"""
        return json.dumps(data, indent=2, ensure_ascii=False)
    
    def _format_summary(self, data: Dict) -> str:
        """格式化汇总数据"""
        return json.dumps(data, indent=2, ensure_ascii=False)
    
    def _format_context(self, data: Dict) -> str:
        """格式化上下文数据"""
        return json.dumps(data, indent=2, ensure_ascii=False)
