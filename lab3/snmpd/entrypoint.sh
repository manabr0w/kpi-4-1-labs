#!/bin/sh
set -eu
: "${SNMP_COMMUNITY:?SNMP_COMMUNITY is not set}"
: "${SNMP_ALLOWED_NET:?SNMP_ALLOWED_NET is not set}"
sed -e "s|__COMMUNITY__|$SNMP_COMMUNITY|" -e "s|__ALLOWED_NET__|$SNMP_ALLOWED_NET|" \
    /etc/snmp/snmpd.conf.tpl > /etc/snmp/snmpd.conf
exec snmpd -f -Lo -C -c /etc/snmp/snmpd.conf
