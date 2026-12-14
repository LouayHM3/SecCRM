$ErrorActionPreference = 'Stop'
function Invoke-TestDocker {
    docker @args
    if ($LASTEXITCODE -ne 0) { throw "Docker failed: $LASTEXITCODE" }
}

# Temporary cluster accessible only over its private loopback interface.
$container = Invoke-TestDocker run --rm -d --network none --user postgres -e PGDATA=/tmp/pgdata postgres:16 sleep 240
try {
    Invoke-TestDocker exec $container initdb -A trust | Out-Null
    Invoke-TestDocker exec $container pg_ctl -l /tmp/log start
    $migration = (Get-Content -Raw "$PSScriptRoot/../migrations/002_accounts.postgresql.sql").Replace('-- UPDATE', 'UPDATE')
    $fixture = @'
CREATE TABLE organizations(slug varchar(100) PRIMARY KEY);
INSERT INTO organizations VALUES ('default'), ('second');
CREATE TABLE users(id serial PRIMARY KEY, username varchar(100) UNIQUE,
    organization varchar(100) REFERENCES organizations(slug), password_hash varchar(255), is_active boolean);
INSERT INTO users(username,organization,is_active)
SELECT 'test'||n, CASE WHEN n<5 THEN 'default' ELSE 'second' END, true FROM generate_series(1,7) AS n;
'@
    "$fixture`n$migration" | docker exec -i $container psql -v ON_ERROR_STOP=1
    if ($LASTEXITCODE -ne 0) { throw 'Migration failed' }
    Invoke-TestDocker exec $container pg_dump -Fc -f /tmp/test.dump postgres
    Invoke-TestDocker exec $container createdb restored
    Invoke-TestDocker exec $container pg_restore --exit-on-error --single-transaction --no-owner --no-privileges -d restored /tmp/test.dump
    $check = Invoke-TestDocker exec $container psql -At -d restored -c "SELECT count(*), count(*) FILTER (WHERE role='admin') FROM users"
    if ($check -ne '7|2') { throw 'Restore failed' }
    @'
import os, secrets, subprocess, time, json, urllib.request, urllib.error
from sqlalchemy import create_engine, text
from seccrm.security import hash_password

url = 'postgresql+psycopg://postgres@127.0.0.1/restored'
password = secrets.token_hex(16)
os.environ.update(DATABASE_URL=url, JWT_SECRET=secrets.token_hex(32))
with create_engine(url).begin() as db:
    db.execute(text("UPDATE users SET password_hash=:h"), {"h":hash_password(password)})

def api(path, data=None, token=None):
    headers = {"Content-Type":"application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request("http://127.0.0.1:8000/"+path,
        data=json.dumps(data).encode() if data is not None else None, headers=headers)
    with urllib.request.urlopen(req, timeout=5) as response:
        return json.loads(response.read() or "null")

server = subprocess.Popen(["uvicorn","seccrm.main:app"])
try:
    for _ in range(50):
        if server.poll() is not None:
            raise RuntimeError("Startup failed")
        try:
            assert api("ready")["status"] == "ready"
            break
        except urllib.error.URLError:
            time.sleep(.2)
    a,b = [api("api/auth/login", {"username":name,"password":password})["access_token"]
           for name in ("test1","test5")]
    api("api/users", {"username":"reader","password":password}, a)
    api("api/customers", {"name":"Acme"}, a)
    assert len(api("api/audit", token=a)) == 2
    assert api("api/audit", token=b) == api("api/customers", token=b) == []
    api("api/auth/logout", {}, a)
    try:
        api("api/auth/me", token=a)
        raise AssertionError("Token still valid")
    except urllib.error.HTTPError as error:
        assert error.code == 401
    print("PostgreSQL migration, restore, API and isolation OK")
finally:
    server.terminate()
    server.wait()
'@ | docker run --rm -i --network "container:$container" seccrm-api:dev python -
    if ($LASTEXITCODE -ne 0) { throw 'API checks failed' }
} finally {
    if ($container -match '^[a-f0-9]{64}$') { docker stop -t 1 $container | Out-Null }
}
