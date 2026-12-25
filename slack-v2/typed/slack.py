"""What each operation returns, as pydantic models. Fields Slack adds later are kept. The connector itself does not need pydantic."""
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict


class Model(BaseModel):
    model_config = ConfigDict(extra='allow')


class Message(Model):
    ts: str
    type: Optional[str] = None
    text: Optional[str] = None
    user: Optional[str] = None
    bot_id: Optional[str] = None
    thread_ts: Optional[str] = None
    reply_count: Optional[int] = None
    permalink: Optional[str] = None


class Place(Model):
    """A channel, a group conversation or a direct message."""
    id: str
    name: Optional[str] = None
    is_archived: Optional[bool] = None
    is_private: Optional[bool] = None
    is_member: Optional[bool] = None
    num_members: Optional[int] = None
    topic: Optional[Dict[str, Any]] = None
    purpose: Optional[Dict[str, Any]] = None


class Person(Model):
    id: str
    name: str
    real_name: Optional[str] = None
    deleted: Optional[bool] = None
    is_bot: Optional[bool] = None
    profile: Optional[Dict[str, Any]] = None


class PeopleGroup(Model):
    id: str
    handle: str
    name: str
    description: Optional[str] = None
    users: Optional[List[str]] = None


class File(Model):
    id: str
    title: Optional[str] = None
    name: Optional[str] = None
    mimetype: Optional[str] = None
    size: Optional[int] = None
    permalink: Optional[str] = None


class Pinned(Model):
    type: str
    created: int
    created_by: str
    message: Optional[Message] = None
    file: Optional[File] = None


class SentTo(Model):
    channel: str
    ts: str


class Ok(Model):
    """Every answer of Slack that is not an error."""
    ok: bool


class Sent(Ok):
    channel: str
    ts: str
    message: Optional[Message] = None


class SentForms(Ok):
    messages: List[SentTo]


class SentToOne(Ok):
    message_ts: str


class Deleted(Ok):
    channel: str
    ts: str


class Link(Ok):
    channel: str
    permalink: str


class Messages(Ok):
    messages: List[Message]
    has_more: Optional[bool] = None


class PinnedItems(Ok):
    items: List[Pinned]


class Emojis(Ok):
    emoji: Dict[str, str]


class Channel(Ok):
    channel: Place


class Channels(Ok):
    channels: List[Place]
    count: Optional[int] = None


class Members(Ok):
    members: List[str]


class People(Ok):
    members: List[Person]


class OneOrMorePeople(Ok):
    """`user` when one person is asked for, `members` and `count` when a name or alias is searched."""
    user: Optional[Person] = None
    members: Optional[List[Person]] = None
    count: Optional[int] = None


class Group(Ok):
    usergroup: PeopleGroup


class Groups(Ok):
    usergroups: List[PeopleGroup]


class GroupMembers(Ok):
    users: List[str]


class Uploaded(Ok):
    file: File
    files: List[File]


class FileInfo(Ok):
    file: File


class ApprovalChannel(Ok):
    channels: List[str]
    connector: str


# The three operations that fill the pickers return plain lists of text and have no model.
OPERATION_MODELS = {
    'send_message': Sent, 'send_input': SentForms, 'send_ephemeral_message': SentToOne, 'update_message': Sent, 'delete_message': Deleted,
    'get_message_link': Link, 'get_message_history': Messages, 'get_conversations_replies': Messages,
    'add_reactions': Ok, 'remove_reaction': Ok, 'pin_message': Ok, 'unpin_message': Ok, 'get_pinned_items': PinnedItems, 'get_emojis': Emojis,
    'create_channel': Channel, 'create_multi_person_direct_message': Channel, 'list_channels': Channels, 'search_channel': Channels,
    'get_channel_info': Channel, 'get_channel_members': Members, 'rename_channel': Channel, 'set_channel_topic': Channel,
    'set_channel_purpose': Channel, 'invite_user_to_channel': Channel, 'remove_user_from_channel': Ok, 'join_channel': Channel,
    'leave_channel': Ok, 'archive_channel': Ok, 'unarchive_channel': Ok, 'close_channel': Ok,
    'list_users': People, 'get_user': OneOrMorePeople, 'create_group': Group, 'get_user_groups': Groups, 'get_users_from_group': GroupMembers,
    'update_users_in_user_group': Group, 'upload_file': Uploaded, 'get_file_info': FileInfo, 'delete_file': Ok,
    'call_api': Ok, 'set_approval_channel': ApprovalChannel,
}
