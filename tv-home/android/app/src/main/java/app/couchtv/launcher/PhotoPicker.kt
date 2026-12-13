package app.couchtv.launcher

/** Android TV's stand in for a missing file picker: it only says "You don't have an app that can do this". */
fun isPlaceholderPicker(packageName: String): Boolean = packageName.endsWith(".frameworkpackagestubs")
