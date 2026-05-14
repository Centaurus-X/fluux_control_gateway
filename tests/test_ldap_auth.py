from product_proxy_gateway.ldap_auth import (
    build_ldap_user_filter,
    escape_ldap_filter_value,
    ldap_entry_to_identity,
    map_ldap_groups_to_roles,
)


def make_ldap_config():
    return {
        "provider_id": "openldap_default",
        "user_filter_template": "(&(objectClass=inetOrgPerson)(uid={username}))",
        "default_roles": ["operator"],
        "attributes": {
            "username": "uid",
            "display_name": "cn",
            "email": "mail",
            "groups": "memberOf",
        },
        "group_role_map": {
            "cn=proxy-admins,ou=groups,dc=example,dc=org": ["admin", "service"],
            "cn=proxy-engineers,ou=groups,dc=example,dc=org": ["engineer", "operator"],
        },
    }


def test_escape_ldap_filter_value():
    assert escape_ldap_filter_value("a*b(c)d\\e") == r"a\2ab\28c\29d\5ce"


def test_build_ldap_user_filter_escapes_username():
    ldap_config = make_ldap_config()
    result = build_ldap_user_filter("philipp*)(uid=*)", ldap_config)
    assert result == r"(&(objectClass=inetOrgPerson)(uid=philipp\2a\29\28uid=\2a\29))"


def test_map_ldap_groups_to_roles():
    ldap_config = make_ldap_config()
    roles = map_ldap_groups_to_roles(
        ["CN=proxy-engineers, OU=groups, DC=example, DC=org"],
        ldap_config,
    )
    assert roles == ["engineer", "operator"]


def test_ldap_entry_to_identity_maps_default_and_group_roles():
    ldap_config = make_ldap_config()
    entry = {
        "dn": "uid=philipp,ou=people,dc=example,dc=org",
        "attributes": {
            "uid": ["philipp"],
            "cn": ["Philipp"],
            "mail": ["philipp@example.org"],
            "memberOf": ["cn=proxy-admins,ou=groups,dc=example,dc=org"],
        },
    }
    identity = ldap_entry_to_identity(entry, ldap_config)
    assert identity["provider_id"] == "openldap_default"
    assert identity["username"] == "philipp"
    assert identity["display_name"] == "Philipp"
    assert identity["email"] == "philipp@example.org"
    assert identity["roles"] == ["admin", "operator", "service"]
