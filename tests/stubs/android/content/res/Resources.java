package android.content.res;
public class Resources {
    public static class NotFoundException extends RuntimeException {}
    public String name = "recent_apps", pkg = "com.android.systemui", type = "id";
    public int lookups;
    public String getResourceEntryName(int id) {
        lookups++;
        if (name == null) throw new NotFoundException();
        return name;
    }
    public String getResourcePackageName(int id) { return pkg; }
    public String getResourceTypeName(int id) { return type; }
}
