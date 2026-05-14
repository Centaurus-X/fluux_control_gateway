from __future__ import annotations

from typing import Any


def escape_ldap_filter_value(value: str) -> str:
    replacements = {
        "\\": r"\5c",
        "*": r"\2a",
        "(": r"\28",
        ")": r"\29",
        "\x00": r"\00",
    }
    result = ""
    for char in value:
        result += replacements.get(char, char)
    return result


def normalize_dn(value: str) -> str:
    return ",".join(part.strip().lower() for part in value.split(","))


def first_attribute_value(attributes: dict[str, Any], name: str, default: str = "") -> str:
    value = attributes.get(name)
    if isinstance(value, list):
        if value:
            return str(value[0])
        return default
    if value is None:
        return default
    return str(value)


def list_attribute_values(attributes: dict[str, Any], name: str) -> list[str]:
    value = attributes.get(name)
    if isinstance(value, list):
        return [str(item) for item in value]
    if value is None:
        return []
    return [str(value)]


def build_ldap_user_filter(username: str, ldap_config: dict[str, Any]) -> str:
    template = ldap_config.get(
        "user_filter_template",
        "(&(objectClass=inetOrgPerson)(uid={username}))",
    )
    safe_username = escape_ldap_filter_value(username)
    return str(template).replace("{username}", safe_username)


def map_ldap_groups_to_roles(groups: list[str], ldap_config: dict[str, Any]) -> list[str]:
    group_role_map = ldap_config.get("group_role_map", {})
    normalized_groups = {normalize_dn(group) for group in groups}
    roles: list[str] = []
    for group_dn, mapped_roles in group_role_map.items():
        if normalize_dn(str(group_dn)) in normalized_groups:
            for role in mapped_roles or []:
                if str(role) not in roles:
                    roles.append(str(role))
    return sorted(roles)


def ldap_entry_to_identity(entry: dict[str, Any], ldap_config: dict[str, Any]) -> dict[str, Any]:
    attributes = entry.get("attributes", {})
    attribute_config = ldap_config.get("attributes", {})
    username_attr = attribute_config.get("username", "uid")
    display_name_attr = attribute_config.get("display_name", "cn")
    email_attr = attribute_config.get("email", "mail")
    groups_attr = attribute_config.get("groups", "memberOf")

    groups = list_attribute_values(attributes, groups_attr)
    default_roles = [str(role) for role in ldap_config.get("default_roles", [])]
    mapped_roles = map_ldap_groups_to_roles(groups, ldap_config)
    roles = sorted(set(default_roles + mapped_roles))

    dn = str(entry.get("dn", ""))
    username = first_attribute_value(attributes, username_attr, dn)
    display_name = first_attribute_value(attributes, display_name_attr, username)
    email = first_attribute_value(attributes, email_attr, "")

    return {
        "provider_id": ldap_config.get("provider_id", "openldap_default"),
        "external_subject": dn,
        "username": username,
        "display_name": display_name,
        "email": email,
        "groups": groups,
        "roles": roles,
        "raw_profile": dict(attributes),
    }


def authenticate_ldap_password(username: str, password: str, ldap_config: dict[str, Any]) -> dict[str, Any]:
    if not ldap_config.get("enabled", False):
        raise PermissionError("LDAP provider is disabled")
    if not username or not password:
        raise PermissionError("LDAP username and password are required")

    try:
        import ldap3
    except ImportError as exc:
        raise RuntimeError("ldap3 is required for LDAP authentication") from exc

    server_uri = ldap_config.get("server_uri", "ldap://127.0.0.1:389")
    start_tls = bool(ldap_config.get("start_tls", True))
    use_ssl = bool(ldap_config.get("use_ssl", False))
    bind_dn = ldap_config.get("bind_dn", "")
    bind_password = ldap_config.get("bind_password", "")
    user_base_dn = ldap_config.get("user_base_dn", "")
    attributes_config = ldap_config.get("attributes", {})
    attributes = list({str(value) for value in attributes_config.values() if value})
    user_filter = build_ldap_user_filter(username, ldap_config)

    server = ldap3.Server(server_uri, use_ssl=use_ssl, get_info=ldap3.NONE)
    service_connection = ldap3.Connection(server, user=str(bind_dn), password=str(bind_password), auto_bind=False)
    if not service_connection.bind():
        raise PermissionError("LDAP service bind failed")
    if start_tls:
        if not service_connection.start_tls():
            service_connection.unbind()
            raise PermissionError("LDAP StartTLS failed")
    if not service_connection.search(str(user_base_dn), user_filter, attributes=attributes):
        service_connection.unbind()
        raise PermissionError("LDAP user not found")
    if len(service_connection.entries) != 1:
        service_connection.unbind()
        raise PermissionError("LDAP user lookup must return exactly one entry")

    found_entry = service_connection.entries[0]
    user_dn = str(found_entry.entry_dn)
    entry = {
        "dn": user_dn,
        "attributes": found_entry.entry_attributes_as_dict,
    }
    service_connection.unbind()

    user_connection = ldap3.Connection(server, user=user_dn, password=password, auto_bind=False)
    if start_tls:
        if not user_connection.start_tls():
            user_connection.unbind()
            raise PermissionError("LDAP user StartTLS failed")
    if not user_connection.bind():
        user_connection.unbind()
        raise PermissionError("LDAP user bind failed")
    user_connection.unbind()
    return ldap_entry_to_identity(entry, ldap_config)
