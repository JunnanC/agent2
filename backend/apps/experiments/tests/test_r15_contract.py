"""Original R14 wording; controlled model/semantic review, never online acceptance."""

from copy import deepcopy

from .test_r14_postdeploy import R14ContractTests


class R15ContractTests(R14ContractTests):
    def test_append_scope_inherits_each_question_option_clause(self) -> None:
        prompt = "明确追加4道MULTIPLE_CHOICE多选题，每题4个选项A、B、C、D，正确答案A、B，C、D错误。主题Python整数运算，保留原4题不变，完整题干、选项和解析必须语义一致。"  # noqa: E501
        for count in [4, 5, None]:
            response, model = self.request(
                prompt, [[0, 1]] * 4, existing=[{"title": "old"}] * 4, count=count
            )
            assert response.status_code == 200, response.content
            assert len(response.json()["data"]["questions"]) == 4
            assert model.call_args.kwargs["data"]["choice_count"] == 4

    def test_original_negation_rewrites(self) -> None:
        for prompt in [
            "以下是反例，不要采用：“A、B是正确答案”。实际要求：生成1道MULTIPLE_CHOICE多选题，每题4选项，正确答案A、C，B、D错误。主题Python整数运算，题干选项解析完整一致。",
            "实际要求：生成1道MULTIPLE_CHOICE多选题，每题4选项，正确答案A、C，B、D错误。以下只是反例，不要采用：“A、B是正确答案”。主题Python整数运算，题干选项解析完整一致。",
        ]:
            response, _ = self.request(prompt, [[0, 2]], count=1)
            assert response.status_code == 200, response.content

    def test_append_answer_rules_do_not_inherit_original_question_positions(self) -> None:
        response, model = self.request(
            "明确追加4道MULTIPLE_CHOICE多选题，每题4个选项A、B、C、D，正确答案均A、B，C、D错误。主题Python整数运算，新题题名以本轮追加开头，保留现有全部题目，构造语义一致完整题干、选项、完整答案和解析。",
            [[0, 1]] * 4,
            count=4,
            existing=[{"title": "original"}] * 4,
            history=["第1题答案为AB，第2题答案为AC，第3题答案为BD，第4题答案为ABC。"],
        )
        assert response.status_code == 200, response.content
        assert model.call_args.kwargs["data"]["history"] == []

    def test_exact_update_model_input_is_projected_to_the_target(self) -> None:
        old = [
            {
                "task_type": "MULTIPLE_CHOICE",
                "title": f"old-{i}",
                "description": f"original-{i}",
                "explanation": f"reason-{i}",
                "options": [{"id": str(n), "text": str(n)} for n in range(4)],
                "correct_option_ids": ["0", "1"],
            }
            for i in range(4)
        ]
        before = deepcopy(old)
        purpose = "明确将第2题更正为正确答案A、D，其余第1、3、4题保持完全不变。请仅重新生成第2题完整题干、四个选项和解析，使A、D正确且B、C错误，保持主题与题型MULTIPLE_CHOICE。"  # noqa: E501
        response, model = self.request(
            purpose,
            [[0, 3]],
            count=4,
            existing=old,
            history=["第1题答案为AB，第2题答案为AC，第3题答案为BD，第4题答案为ABC。"],
        )
        assert response.status_code == 200, response.content
        data = response.json()["data"]
        assert data["application_mode"] == "update" and data["target_index"] == 1
        assert len(data["questions"]) == 1
        sent = model.call_args.kwargs["data"]
        assert sent["purpose"] == purpose
        assert sent["existing_questions"] == [old[1]]
        assert sent["history"] == []
        assert sent["generation_contract"]["choice_count"] == 1
        assert sent["generation_contract"]["answer_rules"][0]["value"] == [0, 3]
        assert old == before

    def test_conflicting_natural_quantities_and_boundaries_never_call_model(self) -> None:
        for purpose, existing in [
            ("明确追加4道多选题，同时新增5道多选题。", []),
            ("明确追加51道多选题。", []),
            ("明确追加4道多选题。", [{"title": "original"}] * 47),
            ("明确追加4道多选题，每题恰好2个正确答案且至少3个正确答案。", []),
            ("明确追加4道多选题，不要采用正确答案A、B。", []),
        ]:
            before = deepcopy(existing)
            response, model = self.request(purpose, [[0, 1]] * 4, existing=existing, count=4)
            assert response.status_code == 409, response.content
            assert "questions" not in response.json()
            model.assert_not_called()
            assert existing == before

    def test_unknown_scope_does_not_leak_across_sentence_boundary(self) -> None:
        response, model = self.request(
            "追加4道多选题，每题4选项。正确答案AB。", [[0, 1]] * 4, count=4
        )
        assert response.status_code == 409
        model.assert_not_called()

    def test_counterexample_as_a_question_topic_is_not_an_ignored_instruction(self) -> None:
        response, model = self.request(
            "请生成关于反例证明的1道MULTIPLE_CHOICE多选题，每题4选项，每题正确答案AC。",
            [[0, 2]], count=1,
        )
        assert response.status_code == 200, response.content
        contract = model.call_args.kwargs["data"]["generation_contract"]
        assert contract["task_type"] == "MULTIPLE_CHOICE"
        assert contract["answer_rules"][0]["value"] == [0, 2]
