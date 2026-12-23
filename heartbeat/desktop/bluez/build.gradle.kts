// The Linux transport. Windows or macOS would be a sibling module implementing WatchTransport.
dependencies {
    api(project(":core"))
    implementation("com.github.hypfvieh:dbus-java-core:5.2.2")
    runtimeOnly("com.github.hypfvieh:dbus-java-transport-native-unixsocket:5.2.2")
    runtimeOnly("org.slf4j:slf4j-nop:2.0.17")
}
