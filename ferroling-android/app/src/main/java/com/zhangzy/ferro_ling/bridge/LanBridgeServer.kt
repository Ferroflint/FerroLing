package com.zhangzy.ferro_ling.bridge

import android.content.Context
import android.os.Build
import org.json.JSONObject
import java.io.BufferedReader
import java.io.BufferedWriter
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.Inet4Address
import java.net.InetAddress
import java.net.NetworkInterface
import java.net.ServerSocket
import java.net.Socket
import java.util.concurrent.CopyOnWriteArrayList
import kotlin.concurrent.thread

/**
 * Zero-dependency LAN server (TCP NDJSON on port 48765 + UDP discovery beacon on port 48766).
 */
object LanBridgeServer {

    const val TCP_PORT = 48765
    const val UDP_DISCOVERY_PORT = 48766

    private data class ClientConn(
        val socket: Socket,
        val writer: BufferedWriter,
    )

    private val clients = CopyOnWriteArrayList<ClientConn>()

    @Volatile
    private var running = false

    private var serverSocket: ServerSocket? = null

    val connectedClientCount: Int
        get() = clients.size

    @Synchronized
    fun start(context: Context) {
        if (running) return
        running = true

        // 1. TCP accept loop
        thread(name = "FerroLing-TCP-Accept", isDaemon = true) {
            try {
                val ss = ServerSocket(TCP_PORT)
                ss.reuseAddress = true
                serverSocket = ss
                while (running) {
                    val sock = try {
                        ss.accept()
                    } catch (_: Exception) {
                        break
                    }
                    handleClient(sock)
                }
            } catch (_: Exception) {
                running = false
            }
        }

        // 2. UDP auto-discovery beacon loop
        thread(name = "FerroLing-UDP-Beacon", isDaemon = true) {
            var udp: DatagramSocket? = null
            try {
                udp = DatagramSocket()
                udp.broadcast = true
                val broadcastAddr = InetAddress.getByName("255.255.255.255")
                while (running) {
                    try {
                        val payload = JSONObject().apply {
                            put("type", "ferroling_beacon")
                            put("version", 1)
                            put("device", Build.MODEL ?: "Android")
                            put("port", TCP_PORT)
                        }.toString().toByteArray(Charsets.UTF_8)
                        val packet = DatagramPacket(
                            payload,
                            payload.size,
                            broadcastAddr,
                            UDP_DISCOVERY_PORT
                        )
                        udp.send(packet)
                    } catch (_: Exception) {
                    }
                    Thread.sleep(2000)
                }
            } catch (_: Exception) {
            } finally {
                try {
                    udp?.close()
                } catch (_: Exception) {
                }
            }
        }

        // 3. Periodic heartbeat push (keeps time sync fresh)
        thread(name = "FerroLing-Heartbeat", isDaemon = true) {
            while (running) {
                try {
                    if (clients.isNotEmpty()) {
                        broadcastSessionsJson(MediaSessionBridge.buildSessionsJson())
                    }
                    Thread.sleep(1500)
                } catch (_: Exception) {
                }
            }
        }
    }

    private fun handleClient(socket: Socket) {
        thread(name = "FerroLing-Client-${socket.inetAddress.hostAddress}", isDaemon = true) {
            val writer = BufferedWriter(OutputStreamWriter(socket.getOutputStream(), Charsets.UTF_8))
            val reader = BufferedReader(InputStreamReader(socket.getInputStream(), Charsets.UTF_8))
            val conn = ClientConn(socket, writer)
            clients.add(conn)
            MediaSessionBridge.notifyListenerStateChanged()

            // Immediately send current snapshot
            sendLine(conn, MediaSessionBridge.buildSessionsJson())

            try {
                while (running && !socket.isClosed) {
                    val line = reader.readLine() ?: break
                    processIncomingLine(line)
                }
            } catch (_: Exception) {
            } finally {
                clients.remove(conn)
                try {
                    socket.close()
                } catch (_: Exception) {
                }
                MediaSessionBridge.notifyListenerStateChanged()
            }
        }
    }

    private fun processIncomingLine(line: String) {
        val trimmed = line.trim()
        if (trimmed.isEmpty()) return
        try {
            val obj = JSONObject(trimmed)
            if (obj.optString("type") == "command") {
                val action = obj.optString("action", "")
                val pkg = obj.optString("package", "")
                val posMs = obj.optLong("position_ms", 0L)
                MediaSessionBridge.dispatchCommand(action, pkg, posMs)
            }
        } catch (_: Exception) {
        }
    }

    fun broadcastSessionsJson(jsonLine: String) {
        for (conn in clients) {
            if (!sendLine(conn, jsonLine)) {
                clients.remove(conn)
                try {
                    conn.socket.close()
                } catch (_: Exception) {
                }
                MediaSessionBridge.notifyListenerStateChanged()
            }
        }
    }

    private fun sendLine(conn: ClientConn, line: String): Boolean {
        return try {
            synchronized(conn.writer) {
                conn.writer.write(line)
                conn.writer.newLine()
                conn.writer.flush()
            }
            true
        } catch (_: Exception) {
            false
        }
    }

    fun getLocalIpv4(): String {
        try {
            val ifaces = NetworkInterface.getNetworkInterfaces() ?: return "未知"
            while (ifaces.hasMoreElements()) {
                val iface = ifaces.nextElement()
                if (!iface.isUp || iface.isLoopback) continue
                val addrs = iface.inetAddresses
                while (addrs.hasMoreElements()) {
                    val addr = addrs.nextElement()
                    if (addr is Inet4Address && !addr.isLoopbackAddress) {
                        val ip = addr.hostAddress ?: continue
                        if (ip.startsWith("192.168.") || ip.startsWith("10.") || ip.startsWith("172.")) {
                            return ip
                        }
                    }
                }
            }
        } catch (_: Exception) {
        }
        return "请连接 Wi-Fi"
    }
}
