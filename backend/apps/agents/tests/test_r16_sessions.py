"""Refresh within a login restores history; a new login hides old evidence."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts.tests.helpers import create_user
from apps.agents.models import AgentMessage, AgentSession, CourseAgentProfile
from apps.agents.selectors import current_messages, current_session_for_user
from apps.agents.services import create_agent_session
from apps.agents.tests.test_agents import AgentSafetyTests
from apps.core.errors import ResourceNotFound


class R16SessionRestoreTests(AgentSafetyTests):
    def test_refresh_restore_and_relogin_message_boundary(self) -> None:
        session = create_agent_session(
            actor=self.student, course_id=self.course.public_id,
            mode="KNOWLEDGE_QA", context=self.context,
        )
        old = AgentMessage.objects.create(
            session=session, role="USER", body="previous login secret", trace_id="old-login",
        )
        found = current_session_for_user(
            actor=self.student, course_id=self.course.public_id, mode="KNOWLEDGE_QA",
        )
        assert found and found.pk == session.pk
        assert list(current_messages(found).values_list("pk", flat=True)) == [old.pk]
        type(self.student).objects.filter(pk=self.student.pk).update(
            last_login_at=timezone.now() + timedelta(seconds=1),
        )
        self.student.refresh_from_db()
        restored = current_session_for_user(
            actor=self.student, course_id=self.course.public_id, mode="KNOWLEDGE_QA",
        )
        assert restored and restored.pk == session.pk
        assert not current_messages(restored).exists()
        assert AgentMessage.objects.filter(pk=old.pk).exists()

    def test_restore_checks_user_task_mode_and_current_profile(self) -> None:
        session = create_agent_session(
            actor=self.student, course_id=self.course.public_id,
            task_id=self.task.public_id, mode="KNOWLEDGE_QA", context=self.context,
        )
        assert current_session_for_user(
            actor=self.student, course_id=self.course.public_id, mode="KNOWLEDGE_QA",
        ) is None
        with pytest.raises(ResourceNotFound):
            current_session_for_user(
                actor=create_user(), course_id=self.course.public_id, mode="KNOWLEDGE_QA",
            )
        with pytest.raises(ResourceNotFound):
            current_session_for_user(
                actor=self.student, course_id=self.course.public_id,
                mode="KNOWLEDGE_QA", task_id="someone-else",
            )
        CourseAgentProfile.objects.filter(pk=self.profile.pk).update(version_no=2)
        assert current_session_for_user(
            actor=self.student, course_id=self.course.public_id,
            mode="KNOWLEDGE_QA", task_id=self.task.public_id,
        ) is None
        assert AgentSession.objects.filter(pk=session.pk).exists()
