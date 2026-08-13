"""Version-controlled GraphQL directory documents."""
# ruff: noqa: E501

_GROUP = "id name description status memberCount createdAt updatedAt"
MEMBERS = """query Members($first: Int!, $after: String, $search: String, $status: String) { members(first: $first, after: $after, search: $search, status: $status) { items { id email fullName status } pageInfo { endCursor hasNextPage } totalCount } }"""
GROUPS = f"""query Groups($first: Int!, $after: String, $search: String, $status: String) {{ groups(first: $first, after: $after, search: $search, status: $status) {{ items {{ {_GROUP} }} pageInfo {{ endCursor hasNextPage }} totalCount }} }}"""
CREATE_GROUP = f"""mutation CreateGroup($input: CreateGroupInput!) {{ createGroup(input: $input) {{ {_GROUP} }} }}"""
UPDATE_GROUP = f"""mutation UpdateGroup($input: UpdateGroupInput!) {{ updateGroup(input: $input) {{ {_GROUP} }} }}"""
DELETE_GROUP = """mutation DeleteGroup($input: DeleteGroupInput!) { deleteGroup(input: $input) }"""
ADD_GROUP_MEMBER = (
    """mutation AddGroupMember($input: AddGroupMemberInput!) { addGroupMember(input: $input) }"""
)
REMOVE_GROUP_MEMBER = """mutation RemoveGroupMember($input: RemoveGroupMemberInput!) { removeGroupMember(input: $input) }"""
