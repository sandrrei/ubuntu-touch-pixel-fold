/*
 * felix: calls over Wi-Fi without mobile coverage.
 *
 * telepathy-ofono reports the line as available only while the modem is
 * registered to a mobile network, and the Phone app refuses to dial otherwise.
 * This library is preloaded into telepathy-ofono. While felix-vowifid says
 * "registered" (/run/felix/vowifi-state) and the modem has no network, it
 * answers "registered" instead. In all other cases nothing changes.
 *
 * Emergency numbers take the same path as before: oFono and the modem.
 */
#include <QDebug>
#include <QFile>
#include <QFileSystemWatcher>
#include <QObject>
#include <QPointer>

#include <dlfcn.h>

// As in ofono-qt; only the two methods that are replaced
class OfonoNetworkRegistration : public QObject
{
public:
    QString status() const;
    QString name() const;
};

typedef QString (*Getter)(const OfonoNetworkRegistration *);

static QString stateFile()
{
    const QByteArray path = qgetenv("FELIX_VOWIFI_STATE");
    return path.isEmpty() ? QStringLiteral("/run/felix/vowifi-state") : QString::fromLocal8Bit(path);
}

static bool readState()
{
    QFile f(stateFile());
    return f.open(QIODevice::ReadOnly) && f.readAll().trimmed() == "registered";
}

static QString original(const char *symbol, const OfonoNetworkRegistration *self)
{
    const Getter f = reinterpret_cast<Getter>(dlsym(RTLD_NEXT, symbol));
    return f ? f(self) : QString();
}

static bool hasNetwork(const QString &status)
{
    return status == QLatin1String("registered") || status == QLatin1String("roaming");
}

static bool wifi(const OfonoNetworkRegistration *self)
{
    static bool on = false;
    static QFileSystemWatcher *watcher = nullptr;

    // One line, one watcher; the directory, because the file is replaced
    if (!watcher || !watcher->parent()) {
        OfonoNetworkRegistration *obj = const_cast<OfonoNetworkRegistration *>(self);
        const QString dir = stateFile().section(QLatin1Char('/'), 0, -2);

        on = readState();
        watcher = new QFileSystemWatcher(obj);
        watcher->addPath(dir);
        QObject::connect(watcher, &QObject::destroyed, []() { watcher = nullptr; });
        QObject::connect(watcher, &QFileSystemWatcher::directoryChanged, obj, [obj]() {
            const bool now = readState();

            if (now != on) {
                on = now;
                qDebug() << "felix: calls over Wi-Fi" << (on ? "available" : "not available");
                QMetaObject::invokeMethod(obj, "statusChanged", Qt::DirectConnection,
                                          Q_ARG(QString, obj->status()));
            }
        });
    }
    return on;
}

QString OfonoNetworkRegistration::status() const
{
    const QString s = original("_ZNK24OfonoNetworkRegistration6statusEv", this);
    const bool w = wifi(this);

    return w && !hasNetwork(s) ? QStringLiteral("registered") : s;
}

QString OfonoNetworkRegistration::name() const
{
    const QString n = original("_ZNK24OfonoNetworkRegistration4nameEv", this);

    return n.isEmpty() && wifi(this) ? QStringLiteral("Wi-Fi") : n;
}
