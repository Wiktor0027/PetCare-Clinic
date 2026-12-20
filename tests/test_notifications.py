"""Testy NotificationDispatcher z kanałami zastąpionymi przez MagicMock."""

from unittest.mock import MagicMock, call

import pytest

from notifications import (
    EMAIL, SMS, MissingContactError, NotificationChannel, NotificationDispatcher,
)

MESSAGE = "Przypomnienie: szczepienie dla Burka"
CONTACT = {"phone": "123456789", "email": "owner@example.com"}


@pytest.fixture
def sms():
    return MagicMock(spec=NotificationChannel)


@pytest.fixture
def email():
    return MagicMock(spec=NotificationChannel)


@pytest.fixture
def dispatcher(sms, email):
    return NotificationDispatcher(sms, email)


def test_sends_via_sms_and_email_with_right_recipients(dispatcher, sms, email):
    result = dispatcher.dispatch(CONTACT, MESSAGE)

    sms.send.assert_called_once_with("123456789", MESSAGE)
    email.send.assert_called_once_with("owner@example.com", MESSAGE)
    assert result.sent == [SMS, EMAIL]
    assert not result.skipped and not result.failed


@pytest.mark.parametrize("channels, used, unused", [
    ((SMS,), "sms", "email"),
    ((EMAIL,), "email", "sms"),
])
def test_only_requested_channel_is_called(dispatcher, sms, email, channels, used, unused):
    mocks = {"sms": sms, "email": email}

    dispatcher.dispatch(CONTACT, MESSAGE, channels=channels)

    mocks[used].send.assert_called_once()
    mocks[unused].send.assert_not_called()


@pytest.mark.parametrize("contact, sent, skipped", [
    ({"phone": "123456789"}, [SMS], [EMAIL]),
    ({"phone": "123456789", "email": "  "}, [SMS], [EMAIL]),
    ({"phone": None, "email": "owner@example.com"}, [EMAIL], [SMS]),
])
def test_missing_one_contact_skips_only_that_channel(dispatcher, sms, email,
                                                      contact, sent, skipped):
    result = dispatcher.dispatch(contact, MESSAGE)

    assert result.sent == sent and result.skipped == skipped
    assert sms.send.called == (SMS in sent)
    assert email.send.called == (EMAIL in sent)


@pytest.mark.parametrize("contact", [None, {}, {"phone": "", "email": None}])
def test_no_contact_raises_and_calls_no_channel(dispatcher, sms, email, contact):
    with pytest.raises(MissingContactError):
        dispatcher.dispatch(contact, MESSAGE)

    sms.send.assert_not_called()
    email.send.assert_not_called()


def test_missing_contact_for_requested_channel_only_raises(dispatcher, sms, email):
    # E-mail jest w kontakcie, ale prosimy wyłącznie o SMS.
    with pytest.raises(MissingContactError):
        dispatcher.dispatch({"email": "owner@example.com"}, MESSAGE, channels=(SMS,))

    email.send.assert_not_called()


def test_failing_channel_does_not_block_the_other(dispatcher, sms, email):
    sms.send.side_effect = ConnectionError("bramka niedostępna")

    result = dispatcher.dispatch(CONTACT, MESSAGE)

    email.send.assert_called_once_with("owner@example.com", MESSAGE)
    assert result.sent == [EMAIL]
    assert "ConnectionError" in result.failed[SMS]


def test_all_channels_failing_raises_runtime_error(dispatcher, sms, email):
    sms.send.side_effect = ConnectionError("sms")
    email.send.side_effect = TimeoutError("smtp")

    with pytest.raises(RuntimeError):
        dispatcher.dispatch(CONTACT, MESSAGE)

    assert sms.send.call_args_list == [call("123456789", MESSAGE)]
    assert email.send.call_args_list == [call("owner@example.com", MESSAGE)]


@pytest.mark.parametrize("message", ["", "   "])
def test_empty_message_is_rejected_before_sending(dispatcher, sms, email, message):
    with pytest.raises(ValueError):
        dispatcher.dispatch(CONTACT, message)

    sms.send.assert_not_called()
    email.send.assert_not_called()


def test_unknown_channel_is_rejected(dispatcher, sms, email):
    with pytest.raises(ValueError):
        dispatcher.dispatch(CONTACT, MESSAGE, channels=("fax",))

    sms.send.assert_not_called()
    email.send.assert_not_called()
