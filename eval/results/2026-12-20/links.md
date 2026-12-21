| Graph | Link | Found | Expected | Pattern edges | Not in the checklist |
|---|---|---|---|---|---|
| before.json | code reads a setting | 10 | 56 | 0 | none |
| before.json | deploy file sets a setting | 229 | 229 | 230 | KB_ADMIN_PASSWORD -> admin.password |
| after.json | code reads a setting | 22 | 56 | 17 | none |
| after.json | deploy file sets a setting | 221 | 229 | 221 | none |
| after_run2.json | code reads a setting | 41 | 56 | 33 | none |
| after_run2.json | deploy file sets a setting | 221 | 229 | 221 | none |
| after_run3.json | code reads a setting | 24 | 56 | 18 | none |
| after_run3.json | deploy file sets a setting | 221 | 229 | 221 | none |

before.json, code reads a setting, missed:

- killbill-catalog -> org.killbill.catalog.frequentValuesCacheSize
- killbill-catalog -> org.killbill.catalog.price.override.delimiter.REC-xml-names-19990114.compliant
- killbill-catalog -> org.killbill.catalog.validation.ignoreSelfReferencingProducts
- killbill-platform-base -> org.killbill.server.enableJasypt
- killbill-platform-base -> org.killbill.server.lookupEnvironmentVariables
- killbill-platform-base -> org.killbill.server.properties
- killbill-platform-osgi-bundles-eureka -> org.killbill.eureka
- killbill-platform-osgi-bundles-graphite -> org.killbill.metrics.graphite.interval
- killbill-platform-osgi-bundles-graphite -> org.killbill.metrics.graphite.prefix
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.bucket
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.interval
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.organization
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.prefix
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.senderType
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.socketTimeout
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.token
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.adminUsername
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.availablePlugins.cache.enabled
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.availablePlugins.cache.expirationSecs
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.availablePlugins.cache.size
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.connectTimeoutSec
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.nexusAuthMethod
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.nexusAuthPassword
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.nexusAuthToken
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.nexusAuthUsername
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.nexusMavenMetadataUrl
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginInstall.coordinate.alwaysTryPublicRepository
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginInstall.coordinate.authMethod
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginInstall.coordinate.authPassword
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginInstall.coordinate.authToken
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginInstall.coordinate.authUsername
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginInstall.coordinate.isVerifySHA1
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginInstall.coordinate.url
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginsDirectory.authMethod
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginsDirectory.authPassword
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginsDirectory.authToken
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginsDirectory.authUsername
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginsDirectory.url
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.readTimeoutSec
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.strictSSL
- killbill-platform-osgi-bundles-kpm -> org.killbill.osgi.bundle.install.dir
- killbill-platform-osgi-bundles-lib-killbill -> org.killbill.billing.osgi.bundles.restart.delay.secs
- killbill-platform-osgi-bundles-logger -> org.killbill.sse.cache.size
- killbill-platform-server -> org.killbill.dao.additionalSeedFiles
- killbill-platform-server -> org.killbill.dao.seedFile
- killbill-util -> org.killbill.security.skipAuthForPlugins

before.json, deploy file sets a setting, missed:

- none

after.json, code reads a setting, missed:

- killbill-catalog -> org.killbill.catalog.price.override.delimiter.REC-xml-names-19990114.compliant
- killbill-platform-base -> org.killbill.server.enableJasypt
- killbill-platform-base -> org.killbill.server.lookupEnvironmentVariables
- killbill-platform-base -> org.killbill.server.properties
- killbill-platform-osgi-bundles-eureka -> org.killbill.eureka
- killbill-platform-osgi-bundles-graphite -> org.killbill.metrics.graphite.interval
- killbill-platform-osgi-bundles-graphite -> org.killbill.metrics.graphite.port
- killbill-platform-osgi-bundles-graphite -> org.killbill.metrics.graphite.prefix
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.bucket
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.database
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.interval
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.organization
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.prefix
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.senderType
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.socketTimeout
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.token
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.availablePlugins.cache.enabled
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.availablePlugins.cache.expirationSecs
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.availablePlugins.cache.size
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginInstall.coordinate.alwaysTryPublicRepository
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginInstall.coordinate.authMethod
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginInstall.coordinate.authPassword
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginInstall.coordinate.authToken
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginInstall.coordinate.authUsername
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginInstall.coordinate.isVerifySHA1
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginInstall.coordinate.url
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginsDirectory.authMethod
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginsDirectory.authPassword
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginsDirectory.authToken
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginsDirectory.authUsername
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginsDirectory.url
- killbill-platform-osgi-bundles-lib-killbill -> org.killbill.billing.osgi.bundles.restart.delay.secs
- killbill-platform-osgi-bundles-logger -> org.killbill.sse.cache.size
- killbill-util -> org.killbill.security.skipAuthForPlugins

after.json, deploy file sets a setting, missed:

- KB_org_killbill_billing_osgi_bundles_jruby_conf_dir -> org.killbill.billing.osgi.bundles.jruby.conf.dir
- KB_org_killbill_billing_plugin_kpm_bundlesPath -> org.killbill.billing.plugin.kpm.bundlesPath
- KB_org_killbill_billing_plugin_kpm_kpmPath -> org.killbill.billing.plugin.kpm.kpmPath
- KB_org_killbill_notificationq_analytics_queue_mode -> org.killbill.notificationq.analytics.queue.mode
- KB_org_killbill_notificationq_main_queue_mode -> org.killbill.notificationq.main.queue.mode
- KB_org_killbill_osgi_bundle_install_dir -> org.killbill.osgi.bundle.install.dir
- KB_org_killbill_security_shiroResourcePath -> org.killbill.security.shiroResourcePath
- KB_org_killbill_server_baseUrl -> org.killbill.server.baseUrl

after_run2.json, code reads a setting, missed:

- killbill-platform-base -> org.killbill.server.enableJasypt
- killbill-platform-base -> org.killbill.server.lookupEnvironmentVariables
- killbill-platform-base -> org.killbill.server.properties
- killbill-platform-osgi-bundles-eureka -> org.killbill.eureka
- killbill-platform-osgi-bundles-graphite -> org.killbill.metrics.graphite.interval
- killbill-platform-osgi-bundles-graphite -> org.killbill.metrics.graphite.prefix
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.bucket
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.organization
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.prefix
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.senderType
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.socketTimeout
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.token
- killbill-platform-osgi-bundles-lib-killbill -> org.killbill.billing.osgi.bundles.restart.delay.secs
- killbill-platform-osgi-bundles-logger -> org.killbill.sse.cache.size
- killbill-util -> org.killbill.security.skipAuthForPlugins

after_run2.json, deploy file sets a setting, missed:

- KB_org_killbill_billing_osgi_bundles_jruby_conf_dir -> org.killbill.billing.osgi.bundles.jruby.conf.dir
- KB_org_killbill_billing_plugin_kpm_bundlesPath -> org.killbill.billing.plugin.kpm.bundlesPath
- KB_org_killbill_billing_plugin_kpm_kpmPath -> org.killbill.billing.plugin.kpm.kpmPath
- KB_org_killbill_notificationq_analytics_queue_mode -> org.killbill.notificationq.analytics.queue.mode
- KB_org_killbill_notificationq_main_queue_mode -> org.killbill.notificationq.main.queue.mode
- KB_org_killbill_osgi_bundle_install_dir -> org.killbill.osgi.bundle.install.dir
- KB_org_killbill_security_shiroResourcePath -> org.killbill.security.shiroResourcePath
- KB_org_killbill_server_baseUrl -> org.killbill.server.baseUrl

after_run3.json, code reads a setting, missed:

- killbill-platform-base -> org.killbill.server.enableJasypt
- killbill-platform-base -> org.killbill.server.lookupEnvironmentVariables
- killbill-platform-base -> org.killbill.server.properties
- killbill-platform-osgi-bundles-eureka -> org.killbill.eureka
- killbill-platform-osgi-bundles-graphite -> org.killbill.metrics.graphite.interval
- killbill-platform-osgi-bundles-graphite -> org.killbill.metrics.graphite.port
- killbill-platform-osgi-bundles-graphite -> org.killbill.metrics.graphite.prefix
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.bucket
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.interval
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.organization
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.prefix
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.senderType
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.socketTimeout
- killbill-platform-osgi-bundles-influxdb -> org.killbill.metrics.influxDb.token
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.availablePlugins.cache.enabled
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.availablePlugins.cache.expirationSecs
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.availablePlugins.cache.size
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginInstall.coordinate.alwaysTryPublicRepository
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginInstall.coordinate.authMethod
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginInstall.coordinate.authPassword
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginInstall.coordinate.authToken
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginInstall.coordinate.authUsername
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginInstall.coordinate.isVerifySHA1
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginInstall.coordinate.url
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginsDirectory.authMethod
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginsDirectory.authPassword
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginsDirectory.authToken
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginsDirectory.authUsername
- killbill-platform-osgi-bundles-kpm -> org.killbill.billing.plugin.kpm.pluginsDirectory.url
- killbill-platform-osgi-bundles-lib-killbill -> org.killbill.billing.osgi.bundles.restart.delay.secs
- killbill-platform-osgi-bundles-logger -> org.killbill.sse.cache.size
- killbill-util -> org.killbill.security.skipAuthForPlugins

after_run3.json, deploy file sets a setting, missed:

- KB_org_killbill_billing_osgi_bundles_jruby_conf_dir -> org.killbill.billing.osgi.bundles.jruby.conf.dir
- KB_org_killbill_billing_plugin_kpm_bundlesPath -> org.killbill.billing.plugin.kpm.bundlesPath
- KB_org_killbill_billing_plugin_kpm_kpmPath -> org.killbill.billing.plugin.kpm.kpmPath
- KB_org_killbill_notificationq_analytics_queue_mode -> org.killbill.notificationq.analytics.queue.mode
- KB_org_killbill_notificationq_main_queue_mode -> org.killbill.notificationq.main.queue.mode
- KB_org_killbill_osgi_bundle_install_dir -> org.killbill.osgi.bundle.install.dir
- KB_org_killbill_security_shiroResourcePath -> org.killbill.security.shiroResourcePath
- KB_org_killbill_server_baseUrl -> org.killbill.server.baseUrl

