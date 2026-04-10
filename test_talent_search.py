"""
测试人才检索路由

运行方式：
    uv run python -c "import asyncio; from test_talent_search import test_search; asyncio.run(test_search())"
"""

import asyncio
import httpx


async def test_search():
    """测试 /api/v1/talent/search 路由"""
    base_url = "http://127.0.0.1:8000"

    # 构造 20 维能力期望向量（0-100 分数）
    # 这里假设期望一个全栈工程师：语言熟练度 90，框架深度 85，算法思维 80...
    query_vector = [
        90,  # language_proficiency
        85,  # framework_depth
        80,  # algorithm_thinking
        75,  # system_design_sense
        85,  # database_mastery
        70,  # security_awareness
        75,  # concurrency_understanding
        80,  # debugging_instinct
        70,  # architecture_vision
        65,  # devops_literacy
        75,  # performance_sensitivity
        70,  # error_handling_discipline
        80,  # api_design_intuition
        75,  # testing_maturity
        60,  # cloud_native_fluency
        80,  # data_modeling_skill
        70,  # cross_domain_synthesis
        75,  # trap_resistance
        80,  # knowledge_consistency
        75,  # seniority_alignment
    ]

    payload = {
        "query_vector": query_vector,
        "top_k": 3,
        "min_score": 0.0,
    }

    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(
                f"{base_url}/api/v1/talent/search",
                json=payload,
                timeout=30.0,
            )
            response.raise_for_status()
            result = response.json()

            print("✅ 人才检索成功")
            print(f"总候选人数：{result['total']}")
            print("\n匹配结果：")
            for idx, candidate in enumerate(result["candidates"], 1):
                print(f"\n{idx}. {candidate['candidate_name']}")
                print(f"   相似度：{candidate['cosine_similarity']:.4f}")
                print(f"   总分：{candidate['overall_score']:.2f}")
                print(f"   录用建议：{candidate['hire_recommendation']}")
                print(f"   评估时间：{candidate['created_at']}")

        except httpx.HTTPStatusError as e:
            print(f"❌ HTTP 错误：{e.response.status_code}")
            print(e.response.text)
        except Exception as e:
            print(f"❌ 请求失败：{e}")


if __name__ == "__main__":
    asyncio.run(test_search())
