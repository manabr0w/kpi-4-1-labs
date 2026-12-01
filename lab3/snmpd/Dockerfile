FROM alpine:3.24.4@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf

RUN apk add --no-cache net-snmp net-snmp-tools
COPY snmpd.conf.tpl entrypoint.sh /etc/snmp/

RUN chmod +x /etc/snmp/entrypoint.sh

EXPOSE 161/udp
ENTRYPOINT ["/etc/snmp/entrypoint.sh"]
