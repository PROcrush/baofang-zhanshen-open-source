import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: panel
    property Item commandHost
    property var stateData: ({})
    signal preparationRequested()
    // 仅在曲库或歌单更新后替换列表，避免现场时钟刷新打断滚动和点击。
    property var libraryData: ({})
    property var setlist: ({})
    function syncCollections() {
        var next = stateData.offlineLibrary || {tracks: stateData.library || []};
        if (next.revision === undefined || next.revision !== libraryData.revision)
            libraryData = next;
        var list = stateData.setlist || {};
        if (list.revision === undefined || list.revision !== setlist.revision)
            setlist = list;
    }
    onStateDataChanged: syncCollections()
    Component.onCompleted: syncCollections()

    readonly property var batch: libraryData.batch || ({})
    readonly property var tracks: libraryData.tracks || []
    readonly property bool offlineOnly: !!libraryData.offlineOnly
    readonly property bool replay: stateData.inputMode ? stateData.inputMode === "replay" : stateData.mode === "replay"
    readonly property bool emptyLibrary: tracks.length === 0 && count("total") === 0
    readonly property bool indexing: count("indexingCount") > 0
    readonly property string indexingText: libraryData.scanning ? "正在扫描音频文件夹" : "正在核验音频 · 剩余 " + count("indexingCount") + " 首"
    readonly property var setlistItems: setlist.items || []
    readonly property int setlistWidth: width < 1180 ? 260 : 320
    property string stateFilter: "all"
    property int rightTab: 0
    property string expandedVersion: ""
    readonly property var batchByVersion: {
        var lookup = Object.create(null);
        for (var row of (batch.rows || [])) lookup[row.versionId] = row;
        return lookup;
    }
    // 统计和筛选共用同一组曲目，新文件生成版本前单独显示核验进度。
    readonly property var groups: {
        var result = {all: tracks, ready: [], review: [], missing: [], processing: [], query: [], failed: []};
        for (var track of tracks) {
            var phase = trackPhase(track);
            if (track.offlineReady && !track.needsReview && phase !== "candidate_ready") result.ready.push(track);
            if (track.needsReview || phase === "candidate_ready") result.review.push(track);
            if (track.offlineState === "missing") result.missing.push(track);
            if (track.checkingAudio || processing(phase)) result.processing.push(track);
            if (phase === "query_ready" || (track.canQuery && !processing(phase) && phase !== "failed")) result.query.push(track);
            if ((track.offlineState && ["ready", "missing"].indexOf(track.offlineState) < 0) ||
                    ["failed", "blocked", "unknown", "stale"].indexOf(phase) >= 0) result.failed.push(track);
        }
        return result;
    }
    readonly property var filteredTracks: filterTracks(groups[stateFilter], searchField.text)
    Shortcut {
        sequences: [StandardKey.Find]
        enabled: panel.visible && !panel.emptyLibrary && !reviewDialog.visible && !versionsDialog.visible && !clearConfirm.visible
        onActivated: { searchField.forceActiveFocus(); searchField.selectAll(); }
    }
    function filterTracks(rows, query) {
        var needle = query.trim().toLowerCase();
        if (!needle) return rows;
        var words = needle.split(/\s+/);
        return rows.filter(function(row) {
            var title = (row.title || "").toLowerCase();
            return words.every(function(word) { return title.indexOf(word) >= 0; }) ||
                    (row.path || "").toLowerCase().indexOf(needle) >= 0 ||
                    (row.versionId || "").toLowerCase().indexOf(needle) >= 0;
        });
    }
    function resetFilter() {
        stateFilter = "all";
        searchField.clear();
        searchField.forceActiveFocus();
    }
    function toggleMore(version) { expandedVersion = expandedVersion === version ? "" : version; }
    function inSetlist(version) {
        return setlistItems.some(function(row) { return row.versionId === version; });
    }
    function setlistTone(state) { return state === "ready" ? "green" : state === "review" ? "amber" : "red"; }
    function count(name) { return Number(libraryData[name] || 0); }
    function batchRow(version) { return batchByVersion[version] || {}; }
    function trackPhase(track) { return batchRow(track.versionId).phase || track.preparationPhase || ""; }
    function processing(phase) {
        return ["preflight", "planning", "processing", "polling", "running", "queued", "uploading", "submitting", "publishing"].indexOf(phase) >= 0;
    }
    function trackTone(track) { return track.offlineReady ? (track.needsReview ? "amber" : "green") : track.offlineState && track.offlineState !== "missing" ? "red" : "amber"; }
    function trackLabel(track) { return track.offlineLabel || (track.isDemo ? "回放演示" : track.offlineReady ? "离线就绪" : "未准备歌词"); }
    function phaseLabel(phase) {
        return ({idle:"待规划", ready:"已缓存", candidate_ready:"云端结果待审阅", needs_review:"已缓存 · 待复核",
                 planned:"计划就绪", preflight:"检查文件", planning:"检查文件", running:"批次运行中",
                 completed:"批次结束", processing:"识别中", polling:"等待结果", pending:"待准备", waiting:"待准备",
                 reference_ready:"参考已选择", paused:"已暂停", failed:"失败", blocked:"需处理", unknown:"状态待核对",
                 query_ready:"可继续查询", queued:"云端排队中", uploading:"上传音频", submitting:"提交识别",
                 publishing:"核验歌词", stale:"计划已失效"})[phase] || "待准备";
    }

    readonly property var scopeRows: scope.currentIndex === 2 ? setlistItems : scope.currentIndex === 1 ? filteredTracks : tracks
    readonly property bool scopeMissing: scope.currentIndex === 2 && Number((setlist.counts || {}).gone || 0) > 0
    readonly property bool canPlan: !offlineOnly && !indexing && !libraryData.planning && ["running", "planning"].indexOf(batch.status || "") < 0
    readonly property bool canStart: !!batch.id && !!batch.canStart && canPlan && (batch.rows || []).length > 0
    // 确认不启动任务。暂停后可按原计划继续，新计划、路径变化或新增上传需要重新确认。
    property var reviewedBatch: null
    readonly property bool reviewed: {
        var old = reviewedBatch;
        if (!old || !batch.id || batch.id !== old.id || batch.costUnit !== old.costUnit ||
                cost(batch) > cost(old) || !batch.rows || batch.rows.length !== old.rows.length) return false;
        return batch.rows.every(function(row, i) {
            var prev = old.rows[i];
            return row.versionId === prev.versionId && row.path === prev.path &&
                    (row.phase !== "planned" || (prev.phase === "planned" && row.planId === prev.planId && cost(row) <= cost(prev)));
        });
    }
    function cost(value) { return Number(value.estimatedCost !== undefined ? value.estimatedCost : value.estimatedCostPTC || 0); }
    function costLabel(value) {
        return cost(value).toFixed(6).replace(/(\.\d{4})0{1,2}$/, "$1") + " " + (batch.costUnit || (batch.estimatedCostPTC !== undefined ? "PTC" : "元"));
    }
    function planScope() {
        reviewedBatch = null;
        if (scope.currentIndex === 0) controller.planLibraryBatch();
        else controller.planLibrarySelection(scopeRows.map(function(row) { return row.versionId; }));
    }

    component ToolLink: StudioButton { implicitHeight: 30; font.pixelSize: 12; padding: 9 }

    RowLayout {
        objectName: "libraryToolbar"
        parent: panel.commandHost; visible: panel.visible; anchors.fill: parent; spacing: 2
        ToolLink { iconOnly: panel.width < 1450; objectName: "offlineImportFolder"; iconName: "project"; text: "导入文件夹"; onClicked: controller.importAudioFolder() }
        ToolLink { iconOnly: panel.width < 1450; objectName: "offlineImportTimeline"; iconName: "lyrics"; text: "导入本地字幕"; onClicked: controller.importTimeline() }
        Rectangle { Layout.preferredWidth: 1; Layout.preferredHeight: 16; color: Theme.hairline; Layout.leftMargin: 6; Layout.rightMargin: 6 }
        ToolLink { iconOnly: panel.width < 1450; objectName: "offlineVerify"; iconName: "check"; text: "核验曲库"; hint: "重新核验离线曲库的实际音频版本"; onClicked: controller.verifyOfflineLibrary() }
        ToolLink { iconOnly: panel.width < 1450; objectName: "offlineExportCache"; iconName: "export"; text: "备份歌词库"; hint: "备份本地时间轴与版本索引，不复制原始音频"; onClicked: controller.exportLyricCache() }
        ToolLink { iconOnly: panel.width < 1450; objectName: "offlineImportCache"; iconName: "import"; text: "导入歌词库"; onClicked: controller.importLyricCache() }
        ToolLink { iconOnly: panel.width < 1450; objectName: "offlineRefresh"; iconName:"redo"; text: "刷新"; onClicked: controller.rescanLibrary() }
        Item { Layout.fillWidth: true }
        DarkCheckBox {
            id: offlineToggle
            objectName: "offlineOnlyToggle"
            text: "离线演出"
            checked: panel.offlineOnly
            ToolTip.visible: hovered; ToolTip.text: "只读取本机缓存，暂停云端新提交和续查"
            onClicked: controller.setOfflineOnly(checked)
        }
        ActionButton { objectName: "offlineImportAudio"; Layout.leftMargin: 8; text: "导入音频"; tone: "primary"; implicitHeight: 30; font.pixelSize: 12; padding: 12; onClicked: controller.importAudioBatch() }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 1
        spacing: 1
        RowLayout {
            objectName: "libraryColumns"
            Layout.fillWidth: true; Layout.fillHeight: true; spacing: 1
            // 左：状态筛选
            PanelCard {
                objectName: "libraryStatusColumn"
                visible: !panel.emptyLibrary
                Layout.preferredWidth: panel.width < 1180 ? 176 : 212; Layout.fillHeight: true
                ColumnLayout {
                    objectName: "offlineStatusStrip"
                    anchors.fill: parent; anchors.margins: 10; spacing: 2
                    Text { text: "状态"; color: Theme.secondary; font.pixelSize: 12; font.letterSpacing: 1; Layout.leftMargin: 4; Layout.bottomMargin: 6; Layout.topMargin: 4 }
                    FilterRow { objectName: "offlineStat-all"; Layout.fillWidth: true; text: "全部"; tone: "muted"; value: panel.tracks.length; selected: panel.stateFilter === "all"; onClicked: panel.stateFilter = "all" }
                    FilterRow { objectName: "offlineStat-ready"; Layout.fillWidth: true; text: "可用"; tone: "green"; value: panel.groups.ready.length; selected: panel.stateFilter === "ready"; onClicked: panel.stateFilter = "ready" }
                    FilterRow { objectName: "offlineStat-review"; Layout.fillWidth: true; text: "待复核"; tone: "amber"; value: panel.groups.review.length; selected: panel.stateFilter === "review"; onClicked: panel.stateFilter = "review" }
                    FilterRow { objectName: "offlineStat-missing"; Layout.fillWidth: true; text: "未准备"; tone: "muted"; value: panel.groups.missing.length; selected: panel.stateFilter === "missing"; onClicked: panel.stateFilter = "missing" }
                    FilterRow { objectName: "offlineStat-processing"; Layout.fillWidth: true; text: "处理中"; tone: "blue"; value: panel.groups.processing.length; selected: panel.stateFilter === "processing"; onClicked: panel.stateFilter = "processing" }
                    FilterRow { objectName: "offlineStat-query"; Layout.fillWidth: true; text: "待续查"; tone: "amber"; value: panel.groups.query.length; selected: panel.stateFilter === "query"; onClicked: panel.stateFilter = "query" }
                    FilterRow { objectName: "offlineStat-failed"; Layout.fillWidth: true; text: "失败 / 需处理"; tone: "red"; value: panel.groups.failed.length; selected: panel.stateFilter === "failed"; onClicked: panel.stateFilter = "failed" }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.hairline; Layout.topMargin: 8; Layout.bottomMargin: 8 }
                    Text { objectName: "offlineReadySummary"; Layout.fillWidth: true; Layout.leftMargin: 4; Layout.rightMargin: 4; text: "离线就绪 " + panel.count("ready") + " / " + panel.count("total") + " 首"; color: Theme.text; font.pixelSize: 12; wrapMode: Text.Wrap }
                    Text { objectName: "offlineReadyNotice"; Layout.fillWidth: true; Layout.leftMargin: 4; Layout.rightMargin: 4; text: panel.count("invalid") ? "请先检查原音频和歌词缓存，修复后重新核验曲库。" : panel.count("missing") ? "缺少歌词的歌曲会隐藏字幕。可导入本地字幕或在右侧批量准备。" : panel.groups.review.length ? "演出前请核对待复核的歌词和时间。" : "歌词已缓存，演出前请检查实际客屏画面。"; color: Theme.muted; font.pixelSize: 11; wrapMode: Text.Wrap; lineHeight: 1.3 }
                    Text { visible: panel.indexing; Layout.fillWidth: true; Layout.leftMargin: 4; text: panel.indexingText; color: Theme.amber; font.pixelSize: 11; wrapMode: Text.Wrap }
                    Item { Layout.fillHeight: true }
                    Text { Layout.fillWidth: true; Layout.leftMargin: 4; Layout.rightMargin: 4; text: "可以把音频或文件夹直接拖进来"; color: Theme.muted; font.pixelSize: 10; wrapMode: Text.Wrap }
                }
            }
            // 中：歌曲列表
            PanelCard {
                objectName: "libraryTrackColumn"
                Layout.fillWidth: true; Layout.fillHeight: true
                ColumnLayout {
                    anchors.fill: parent; spacing: 0
                    Item {
                        visible: !panel.emptyLibrary
                        Layout.fillWidth: true; Layout.preferredHeight: 48
                        RowLayout {
                            anchors.fill: parent; anchors.leftMargin: 14; anchors.rightMargin: 10; spacing: 10
                            Text { text: "歌曲"; color: Theme.text; font.pixelSize: Theme.fontSection; font.weight: Font.Medium }
                            Text {
                                text: panel.filteredTracks.length + " 首"; color: Theme.muted; font.pixelSize: 12
                                ToolTip.visible: directoryHover.hovered && !!panel.libraryData.cacheDirectory
                                ToolTip.text: "本地歌词文件库：" + (panel.libraryData.cacheDirectory || "")
                                HoverHandler { id: directoryHover }
                            }
                            Item { Layout.fillWidth: true }
                            StudioButton {
                                objectName: "offlineResetSearch"
                                visible: searchField.text.length > 0 || panel.stateFilter !== "all"
                                text: "重置筛选"; implicitHeight: 30; font.pixelSize: 12; padding: 8
                                onClicked: panel.resetFilter()
                            }
                            TextField {
                                id: searchField
                                objectName: "offlineLibrarySearch"
                                Layout.preferredWidth: panel.width < 1180 ? 170 : 230
                                implicitHeight: 32
                                leftPadding: 12
                                placeholderText: "搜索曲名或路径"
                                Accessible.name: "搜索曲名、路径或音频版本"
                                Keys.onEscapePressed: clear()
                                color: Theme.text
                                placeholderTextColor: Theme.muted
                                selectByMouse: true
                                font.pixelSize: 12
                                background: Rectangle { radius: Theme.radiusControl; color: Theme.sunken; border.color: searchField.activeFocus ? Theme.focus : Theme.hairline; border.width: searchField.activeFocus ? 2 : 1 }
                            }
                        }
                        Rectangle { anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom; height: 1; color: Theme.hairline }
                    }
                    Item {
                        Layout.fillWidth: true; Layout.fillHeight: true
                            ListView {
                                id: trackList
                                objectName: "offlineTrackList"
                                anchors.fill: parent; anchors.margins: 1
                                clip: true
                                spacing: 0
                                model: panel.filteredTracks
                                reuseItems: true
                                ScrollBar.vertical: ScrollBar {}
                                delegate: Rectangle {
                                    id: trackRow
                                    required property var modelData
                                    readonly property bool moreOpen: panel.expandedVersion === modelData.versionId
                                    readonly property var preparationRow: panel.batchRow(modelData.versionId)
                                    readonly property bool demo: !!modelData.isDemo || String(modelData.versionId || "").indexOf("demo:") === 0
                                    readonly property bool canQuery: modelData.canQuery === undefined ? ["processing", "polling", "unknown"].indexOf(preparationRow.phase || "") >= 0 : !!modelData.canQuery
                                    readonly property bool canCorrect: modelData.canCorrect === undefined ? !demo && !!modelData.versionId && modelData.offlineState !== "invalid" && modelData.offlineState !== "changed" : !!modelData.canCorrect
                                    readonly property bool canExport: modelData.canExport === undefined ? !!modelData.offlineReady : !!modelData.canExport
                                    objectName: "offlineTrack-" + (modelData.versionId || "")
                                    width: trackList.width
                                    implicitHeight: trackContents.implicitHeight + 16
                                    height: implicitHeight
                                    color: trackRow.moreOpen ? Theme.elevated : Theme.surface
                                    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.hairline }
                                    TapHandler { acceptedButtons: Qt.RightButton; gesturePolicy: TapHandler.ReleaseWithinBounds; onTapped: panel.toggleMore(trackRow.modelData.versionId) }
                                    ColumnLayout {
                                        id: trackContents
                                        anchors.left: parent.left
                                        anchors.right: parent.right
                                        anchors.top: parent.top
                                        anchors.margins: 8; anchors.leftMargin: 14
                                        spacing: 5
                                        RowLayout {
                                            Layout.fillWidth: true
                                            Text { Layout.fillWidth: true; text: trackRow.modelData.title || "未命名曲目"; color: Theme.text; font.pixelSize: 13; font.weight: Font.Medium; elide: Text.ElideRight }
                                            Text { text: trackRow.modelData.durationText || ""; color: Theme.muted; font.family: Theme.numberFont; font.pixelSize: 10 }
                                            StatusPill { objectName: "offlineDuplicate-" + trackRow.modelData.versionId; visible: Number(trackRow.modelData.duplicateCount || 0) > 0; text: "可能重复 " + (Number(trackRow.modelData.duplicateCount || 0) + 1) + " 份"; tone: "amber"; ToolTip.visible: dupHover.containsMouse; ToolTip.text: "同名、时长差不到 1 秒的另一个文件。确认是同一首后，可只留一份。"; MouseArea { id: dupHover; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.NoButton } }
                                            StatusPill { text: panel.trackLabel(trackRow.modelData); tone: panel.trackTone(trackRow.modelData) }
                                        }
                                        Text {
                                            Layout.fillWidth: true
                                            text: trackRow.modelData.path || trackRow.modelData.versionId || ""
                                            color: Theme.muted; font.family: Theme.numberFont; font.pixelSize: 10
                                            elide: Text.ElideMiddle; textFormat: Text.PlainText
                                            ToolTip.visible: truncated && pathHover.hovered
                                            ToolTip.text: text
                                            HoverHandler { id: pathHover }
                                        }
                                        Text { visible: !!trackRow.modelData.preparationDetail || !!trackRow.preparationRow.detail; Layout.fillWidth: true; text: trackRow.modelData.preparationDetail || trackRow.preparationRow.detail || ""; color: Theme.amber; font.pixelSize: 10; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight }
                                        Flow {
                                            Layout.fillWidth: true
                                            Layout.preferredHeight: childrenRect.height
                                            spacing: 6
                                            ActionButton {
                                                objectName: "offlineSetlist-" + trackRow.modelData.versionId
                                                readonly property bool listed: panel.inSetlist(trackRow.modelData.versionId)
                                                text: listed ? "已在歌单" : "加入歌单"
                                                tone: listed ? "neutral" : "primary"
                                                implicitHeight: 28; font.pixelSize: 11; padding: 9
                                                enabled: !trackRow.demo && !listed
                                                onClicked: {
                                                    var version = trackRow.modelData.versionId;
                                                    controller.addToSetlist(version);
                                                    if (panel.inSetlist(version)) {
                                                        panel.rightTab = 1;
                                                        Qt.callLater(function() { setlistView.positionViewAtEnd(); });
                                                    }
                                                }
                                            }
                                            ActionButton { objectName: "offlineLoadA-" + trackRow.modelData.versionId; text: "回放 A"; implicitHeight: 28; font.pixelSize: 11; padding: 9; enabled: panel.replay; onClicked: controller.loadTrack(trackRow.modelData.versionId, "A") }
                                            ActionButton { objectName: "offlineLoadB-" + trackRow.modelData.versionId; text: "回放 B"; implicitHeight: 28; font.pixelSize: 11; padding: 9; enabled: panel.replay; onClicked: controller.loadTrack(trackRow.modelData.versionId, "B") }
                                            Item { width: 4; height: 1 }
                                            StudioButton { objectName: "offlineMore-" + trackRow.modelData.versionId; text: trackRow.moreOpen ? "收起" : "更多…"; implicitHeight: 28; font.pixelSize: 11; padding: 9; selected: trackRow.moreOpen; onClicked: panel.toggleMore(trackRow.modelData.versionId); Accessible.name: "更多歌词操作" }
                                        }
                                        // 不常用的识别与导出操作收进这里，默认折叠，右键行或点「更多…」展开
                                        Rectangle {
                                            objectName: "offlineMorePanel-" + trackRow.modelData.versionId
                                            visible: trackRow.moreOpen
                                            Layout.fillWidth: true
                                            Layout.topMargin: 2
                                            Layout.preferredHeight: visible ? moreFlow.implicitHeight + 16 : 0
                                            radius: Theme.radiusControl
                                            color: Theme.sunken
                                            border.color: Theme.hairline
                                            Flow {
                                                id: moreFlow
                                                anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
                                                anchors.margins: 8
                                                spacing: 6
                                                ActionButton {
                                                    objectName: "offlinePlan-" + trackRow.modelData.versionId
                                                    text: "生成单曲计划"; implicitHeight: 28; font.pixelSize: 11; padding: 9
                                                    enabled: panel.canPlan && !trackRow.demo && !trackRow.modelData.offlineReady
                                                    onClicked: {
                                                        panel.reviewedBatch = null;
                                                        panel.rightTab = 0;
                                                        controller.planLibraryTrack(trackRow.modelData.versionId);
                                                    }
                                                }
                                                ActionButton { objectName: "offlineQuery-" + trackRow.modelData.versionId; text: "继续查询"; implicitHeight: 28; font.pixelSize: 11; padding: 9; enabled: !panel.offlineOnly && trackRow.canQuery; onClicked: controller.queryLibraryTrack(trackRow.modelData.versionId) }
                                                ActionButton { objectName: "offlineReference-" + trackRow.modelData.versionId; text: "参考纠错"; implicitHeight: 28; font.pixelSize: 11; padding: 9; enabled: trackRow.canCorrect; onClicked: controller.chooseLibraryReference(trackRow.modelData.versionId) }
                                                ActionButton {
                                                    objectName: "offlineLyricVersions-" + trackRow.modelData.versionId
                                                    text: "歌词版本"; implicitHeight: 28; font.pixelSize: 11; padding: 9
                                                    enabled: !!trackRow.modelData.hasLyricVersions || trackRow.modelData.preparationPhase === "candidate_ready"
                                                    onClicked: versionsDialog.showSong(trackRow.modelData)
                                                }
                                                ActionButton { objectName: "offlineLrc-" + trackRow.modelData.versionId; text: "LRC"; implicitHeight: 28; implicitWidth: 48; font.pixelSize: 11; padding: 9; enabled: trackRow.canExport; onClicked: controller.exportLibraryLyrics(trackRow.modelData.versionId, "lrc") }
                                                ActionButton { objectName: "offlineSrt-" + trackRow.modelData.versionId; text: "SRT"; implicitHeight: 28; implicitWidth: 48; font.pixelSize: 11; padding: 9; enabled: trackRow.canExport; onClicked: controller.exportLibraryLyrics(trackRow.modelData.versionId, "srt") }
                                            }
                                        }
                                    }
                                }
                                Column {
                                    anchors.centerIn: parent; spacing: 12
                                    visible: panel.filteredTracks.length === 0 && !panel.emptyLibrary
                                    Text {
                                        text: searchField.text.trim() ? "没有找到符合条件的歌曲" : "这个状态下暂时没有歌曲"
                                        color: Theme.secondary; font.pixelSize: 14
                                    }
                                    ActionButton {
                                        objectName: "offlineShowAll"
                                        anchors.horizontalCenter: parent.horizontalCenter
                                        text: "查看全部歌曲"; onClicked: panel.resetFilter()
                                    }
                                }
                                ImportCard {
                                    objectName: "offlineEmptyImport"
                                    visible: panel.emptyLibrary
                                    anchors.centerIn: parent
                                    width: Math.min(parent.width - 40, 460); height: 200
                                    clickable: !panel.indexing
                                    text: panel.indexing ? panel.indexingText : "导入演出歌曲"; iconName: "audio"
                                    hint: panel.indexing ? "核验完成后，歌曲会逐首出现在曲库里。" : "点击多选音频，或将歌曲、文件夹拖到这里。"
                                    note: "导入仅在本机核验音频，云识别需单独确认。"
                                    onClicked: controller.importAudioBatch()
                                }
                            }
                    }
                }
            }
            // 右：批量准备 / 今晚歌单
            PanelCard {
                objectName: "setlistPanel"
                visible: !panel.emptyLibrary
                Layout.preferredWidth: panel.setlistWidth; Layout.minimumWidth: panel.setlistWidth; Layout.maximumWidth: panel.setlistWidth
                Layout.fillHeight: true
                ColumnLayout {
                    anchors.fill: parent; spacing: 0
                    Item {
                        Layout.fillWidth: true; Layout.preferredHeight: 44
                        RowLayout {
                            anchors.fill: parent; spacing: 0
                            TextTab { objectName: "libraryTab-batch"; Layout.fillWidth: true; text: "批量准备"; selected: panel.rightTab === 0; onClicked: panel.rightTab = 0 }
                            TextTab { objectName: "libraryTab-setlist"; Layout.fillWidth: true; text: Number(panel.setlist.total || 0) ? "今晚歌单 · " + Number(panel.setlist.total || 0) : "今晚歌单"; selected: panel.rightTab === 1; onClicked: panel.rightTab = 1 }
                        }
                        Rectangle { anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom; height: 1; color: Theme.hairline }
                    }
                    StackLayout {
                        Layout.fillWidth: true; Layout.fillHeight: true; currentIndex: panel.rightTab
                        ColumnLayout {
                            objectName: "offlineBatchSection"
                            spacing: 8
                            RowLayout {
                                Layout.fillWidth: true; Layout.leftMargin: 12; Layout.rightMargin: 10; Layout.topMargin: 10; spacing: 6
                                StatusPill { text: panel.phaseLabel(panel.batch.status || "idle"); tone: ["running","planning","preflight","processing","polling"].indexOf(panel.batch.status || "") >= 0 ? "blue" : panel.batch.status === "failed" ? "red" : panel.batch.status === "unknown" || panel.batch.status === "blocked" || panel.batch.status === "paused" ? "amber" : panel.batch.status === "planned" ? "green" : "muted" }
                                Item { Layout.fillWidth: true }
                                StudioButton { objectName: "offlineCloudSettings"; text: "云识别设置"; implicitHeight: 26; font.pixelSize: 11; padding: 9; onClicked: panel.preparationRequested() }
                            }
                            RowLayout {
                                Layout.fillWidth: true; Layout.leftMargin: 12; Layout.rightMargin: 12; spacing: 10
                                Text { text: "计划范围"; color: Theme.secondary; font.pixelSize: 12 }
                                DarkComboBox {
                                    id: scope
                                    objectName: "offlineBatchScope"
                                    Layout.fillWidth: true; Layout.minimumWidth: 120; implicitHeight: 30
                                    model: ["全部歌曲", "当前筛选", "今晚歌单"]
                                    displayText: currentText + " · " + panel.scopeRows.length + " 首"
                                    Accessible.name: "计划范围 " + displayText
                                    enabled: panel.canPlan
                                    onActivated: panel.reviewedBatch = null
                                }
                            }
                            ActionButton {
                                objectName: "offlineBatchPlan"
                                Layout.fillWidth: true; Layout.leftMargin: 12; Layout.rightMargin: 12
                                text: "1  生成计划"; implicitHeight: 34; font.pixelSize: 12
                                hint: "按所选范围在本机核验音频并预估费用，已有缓存直接复用"
                                enabled: panel.canPlan && panel.scopeRows.length > 0 && !panel.scopeMissing
                                onClicked: panel.planScope()
                            }
                            ActionButton {
                                objectName: "offlineBatchReview"; Layout.fillWidth: true; Layout.leftMargin: 12; Layout.rightMargin: 12
                                text: "2  " + (panel.reviewed ? "已确认 · 查看计划" : "审阅曲目和费用")
                                implicitHeight: 34; font.pixelSize: 12
                                enabled: (panel.batch.rows || []).length > 0
                                onClicked: reviewDialog.open()
                            }
                            RowLayout {
                                Layout.fillWidth: true; Layout.leftMargin: 12; Layout.rightMargin: 12; spacing: 6
                                ActionButton {
                                    objectName: "offlineBatchStart"; Layout.fillWidth: true
                                    text: (panel.batch.status === "paused" ? "3  继续准备" : "3  启动准备") + (panel.batch.id ? " · " + Number(panel.batch.total || 0) + " 首" : "")
                                    tone: "primary"; implicitHeight: 34; font.pixelSize: 12
                                    enabled: panel.canStart && panel.reviewed
                                    onClicked: controller.startLibraryBatch(panel.batch.id)
                                }
                                ActionButton { objectName: "offlineBatchPause"; text: "暂停"; implicitHeight: 34; font.pixelSize: 12; enabled: ["running", "planning"].indexOf(panel.batch.status || "") >= 0; onClicked: controller.pauseLibraryBatch() }
                            }
                            Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.hairline; Layout.topMargin: 4 }
                            Text {
                                objectName: "offlineBatchSummary"; Layout.fillWidth: true; Layout.leftMargin: 12; Layout.rightMargin: 12
                                text: !panel.batch.id ? "生成计划只在本机核验文件，确认费用并启动后才会上传。" :
                                    "当前计划 · " + Number(panel.batch.total || 0) + " 首    新任务预估 " + panel.costLabel(panel.batch) +
                                    "\n已缓存 " + Number(panel.batch.ready || 0) + " · 待审阅 " + Number(panel.batch.review || 0) +
                                    " · 待启动 " + Number(panel.batch.planned || 0) + " · 待准备 " + Number(panel.batch.pending || 0) +
                                    " · 需处理 " + Number(panel.batch.failed || 0)
                                color: Theme.secondary; font.pixelSize: 12; wrapMode: Text.Wrap; lineHeight: 1.3
                            }
                            Text {
                                objectName: "offlineBatchBlockedReason"; Layout.fillWidth: true; Layout.leftMargin: 12; Layout.rightMargin: 12
                                text: panel.offlineOnly ? "离线演出已开启。关闭后可继续云识别或查询。" :
                                      panel.indexing ? panel.indexingText :
                                      panel.scopeMissing ? "歌单中有歌曲不在曲库，请重新导入或移出歌单。" :
                                      !panel.scopeRows.length ? "当前范围没有歌曲，请调整范围。" :
                                      !panel.batch.id ? "按当前筛选或今晚歌单准备，可以缩小识别范围。" :
                                      panel.batch.blockedReason || (panel.reviewed ? "已确认当前计划。启动只处理计划内的歌曲。" :
                                      "审阅并确认本次计划。更改范围后，需重新生成计划。")
                                color: panel.offlineOnly || panel.scopeMissing || (panel.batch.id && panel.batch.blockedReason) ? Theme.amber : Theme.muted
                                font.pixelSize: 11; wrapMode: Text.Wrap; lineHeight: 1.3
                            }
                            Item { Layout.fillHeight: true }
                            Text { Layout.fillWidth: true; Layout.leftMargin: 12; Layout.rightMargin: 12; Layout.bottomMargin: 10; text: "歌词库备份包含本地时间轴与版本索引，不复制原始音频；迁移后请核验实际音频版本。"; color: Theme.muted; font.pixelSize: 10; wrapMode: Text.Wrap }
                        }
                        ColumnLayout {
                            spacing: 8
                            RowLayout {
                                Layout.fillWidth: true; Layout.leftMargin: 12; Layout.rightMargin: 8; Layout.topMargin: 8; spacing: 6
                                Text { objectName: "setlistCount"; Layout.fillWidth: true; text: Number(panel.setlist.total || 0) + " 首 · 已放 " + Number(panel.setlist.played || 0); color: Theme.muted; font.pixelSize: 11; elide: Text.ElideRight }
                                StudioButton { objectName: "setlistClearPlayed"; text: "清已放"; implicitHeight: 26; font.pixelSize: 11; padding: 9; visible: Number(panel.setlist.played || 0) > 0; onClicked: controller.clearSetlist(true) }
                                StudioButton { objectName: "setlistClear"; text: "清空"; hint: "清空歌单，曲库不动"; implicitHeight: 26; font.pixelSize: 11; padding: 9; visible: Number(panel.setlist.total || 0) > 0; onClicked: clearConfirm.open() }
                            }
                            ColumnLayout {
                                Layout.fillWidth: true; Layout.fillHeight: true; Layout.leftMargin: 10; Layout.rightMargin: 10; Layout.bottomMargin: 10; spacing: 8
                                Text {
                                    objectName: "setlistReadiness"; Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: 11
                                    readonly property var c: panel.setlist.counts || ({})
                                    text: !Number(panel.setlist.total || 0) ? "在左边点「加入歌单」，排好今晚要放的歌。" : Number(c.missing || 0) + Number(c.gone || 0) + Number(c.review || 0) === 0 ? "全部歌词就绪。" : "就绪 " + Number(c.ready || 0) + " · 待复核 " + Number(c.review || 0) + " · 没歌词 " + (Number(c.missing || 0) + Number(c.gone || 0)) + "，演出前补上。"
                                    color: !Number(panel.setlist.total || 0) ? Theme.muted : Number(c.missing || 0) + Number(c.gone || 0) ? Theme.amber : Number(c.review || 0) ? Theme.amber : Theme.green
                                }
                                ListView {
                                    id: setlistView
                                    objectName: "setlistList"
                                    Layout.fillWidth: true; Layout.fillHeight: true
                                    clip: true; spacing: 4
                                    model: panel.setlistItems
                                    ScrollBar.vertical: ScrollBar {}
                                    delegate: Rectangle {
                                        id: setRow
                                        required property var modelData
                                        objectName: "setlistRow-" + modelData.index
                                        width: setlistView.width; height: 44; radius: Theme.radiusControl
                                        color: setRow.modelData.onDeck ? Theme.accentSoft : rowHover.containsMouse ? Theme.hoverSurface : Theme.elevated
                                        opacity: setRow.modelData.played ? 0.55 : 1
                                        MouseArea { id: rowHover; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.NoButton }
                                        RowLayout {
                                            anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 4; spacing: 6
                                            Text { text: String(setRow.modelData.index + 1); color: Theme.muted; font.family: Theme.numberFont; font.pixelSize: 11; Layout.preferredWidth: 18; horizontalAlignment: Text.AlignRight }
                                            Rectangle { width: 7; height: 7; radius: 4; color: Theme.toneInk(panel.setlistTone(setRow.modelData.state)) }
                                            ColumnLayout {
                                                Layout.fillWidth: true; spacing: 0
                                                Text { Layout.fillWidth: true; text: setRow.modelData.title; color: Theme.text; font.pixelSize: 12; font.strikeout: setRow.modelData.played; elide: Text.ElideRight }
                                                Text { Layout.fillWidth: true; text: (setRow.modelData.onDeck ? "在盘上 · " : setRow.modelData.played ? "已放 · " : "") + setRow.modelData.label + (setRow.modelData.durationText ? " · " + setRow.modelData.durationText : ""); color: setRow.modelData.state === "ready" ? Theme.muted : Theme.amber; font.pixelSize: 10; elide: Text.ElideRight }
                                            }
                                            ToolButton { objectName: "setlistUp-" + setRow.modelData.index; visible: rowHover.containsMouse || activeFocus; enabled: setRow.modelData.index > 0; text: "↑"; implicitWidth: 22; implicitHeight: 24; Accessible.name: "上移"; onClicked: controller.moveSetlistItem(setRow.modelData.index, -1) }
                                            ToolButton { objectName: "setlistDown-" + setRow.modelData.index; visible: rowHover.containsMouse || activeFocus; enabled: setRow.modelData.index < panel.setlistItems.length - 1; text: "↓"; implicitWidth: 22; implicitHeight: 24; Accessible.name: "下移"; onClicked: controller.moveSetlistItem(setRow.modelData.index, 1) }
                                            ToolButton { objectName: "setlistPlayed-" + setRow.modelData.index; visible: rowHover.containsMouse || activeFocus; text: setRow.modelData.played ? "↺" : "✓"; implicitWidth: 22; implicitHeight: 24; Accessible.name: setRow.modelData.played ? "标为没放" : "标为已放"; ToolTip.visible: hovered; ToolTip.text: Accessible.name; onClicked: controller.setSetlistPlayed(setRow.modelData.index, !setRow.modelData.played) }
                                            ToolButton { objectName: "setlistRemove-" + setRow.modelData.index; visible: rowHover.containsMouse || activeFocus; text: "×"; implicitWidth: 22; implicitHeight: 24; Accessible.name: "移出歌单"; onClicked: controller.removeFromSetlist(setRow.modelData.index) }
                                        }
                                    }
                                    Text { anchors.centerIn: parent; visible: panel.setlistItems.length === 0; text: "歌单还是空的"; color: Theme.muted; font.pixelSize: 12 }
                                }
                                ActionButton {
                                    objectName: "setlistPrepare"
                                    Layout.fillWidth: true; implicitHeight: 32; font.pixelSize: 12
                                    visible: panel.setlistItems.length > 0
                                    text: "按今晚歌单准备歌词"
                                    hint: "切换到批量准备，手动生成歌单计划"
                                    onClicked: { if (scope.currentIndex !== 2) panel.reviewedBatch = null; scope.currentIndex = 2; panel.rightTab = 0; }
                                }
                                RowLayout {
                                    Layout.fillWidth: true; spacing: 6
                                    visible: panel.replay && !!panel.setlist.next
                                    Text { Layout.fillWidth: true; text: "下一首放进回放"; color: Theme.muted; font.pixelSize: 11 }
                                    StudioButton { objectName: "setlistLoadA"; text: "A 盘"; implicitHeight: 26; onClicked: controller.loadSetlistNext("A") }
                                    StudioButton { objectName: "setlistLoadB"; text: "B 盘"; implicitHeight: 26; onClicked: controller.loadSetlistNext("B") }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    DropArea {
        id: dropZone
        objectName: "libraryDropArea"
        anchors.fill: parent
        keys: ["text/uri-list"]
        onEntered: function(drag) { drag.accepted = drag.hasUrls && !!(drag.supportedActions & Qt.CopyAction) }
        onDropped: function(drop) {
            if (!drop.hasUrls || !(drop.supportedActions & Qt.CopyAction)) return
            drop.accept(Qt.CopyAction)
            controller.importDroppedPaths(drop.urls)
        }
    }
    Rectangle {
        objectName: "libraryDropHint"
        anchors.fill: parent; anchors.margins: 12
        visible: dropZone.containsDrag
        radius: Theme.radiusCard; color: Theme.accentSoft; opacity: 0.92
        border.color: Theme.accent; border.width: 2
        Column {
            anchors.centerIn: parent; spacing: 6
            Text { anchors.horizontalCenter: parent.horizontalCenter; text: "松手导入"; color: Theme.text; font.pixelSize: 22; font.weight: Font.Medium }
            Text { anchors.horizontalCenter: parent.horizontalCenter; text: "音频和文件夹都可以，子文件夹也会找"; color: Theme.secondary; font.pixelSize: 13 }
        }
    }
    Dialog {
        id: reviewDialog
        objectName: "offlineBatchReviewDialog"
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(920, parent ? parent.width - 48 : 920)
        height: Math.min(620, parent ? parent.height - 48 : 620)
        modal: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        padding: 18
        background: Rectangle { radius: 14; color: Theme.surface; border.color: Theme.strokeStrong }
        contentItem: ColumnLayout {
            spacing: 12
            RowLayout {
                Layout.fillWidth: true
                Text { Layout.fillWidth: true; text: "审阅批量歌词计划"; color: Theme.text; font.pixelSize: 18; font.weight: Font.Medium }
                ActionButton { objectName: "offlineBatchReviewClose"; text: "关闭"; implicitHeight: 32; onClicked: reviewDialog.close() }
            }
            Text { Layout.fillWidth: true; text: "共 " + Number(panel.batch.total || 0) + " 首 · 已缓存 " + Number(panel.batch.ready || 0) + " · 待审阅 " + Number(panel.batch.review || 0) + " · 新任务预估 " + panel.costLabel(panel.batch) + "。上传源为各曲实际音频文件，已缓存曲目直接复用。"; color: Theme.secondary; font.pixelSize: 12; wrapMode: Text.Wrap }
            Text { Layout.fillWidth: true; text: (panel.stateData.preparation || {}).config ? ((panel.stateData.preparation || {}).config.summary || "") : "服务、路线与本机额度请在云识别设置中核验。"; color: Theme.muted; font.pixelSize: 11; wrapMode: Text.Wrap }
            Text { visible: !!panel.batch.blockedReason; Layout.fillWidth: true; text: panel.batch.blockedReason || ""; color: Theme.amber; font.pixelSize: 11; wrapMode: Text.Wrap }
            ListView {
                id: reviewList
                objectName: "offlineBatchReviewList"
                Layout.fillWidth: true
                Layout.fillHeight: true
                model: panel.batch.rows || []
                clip: true
                spacing: 8
                reuseItems: true
                ScrollBar.vertical: ScrollBar {}
                delegate: Rectangle {
                    id: reviewRow
                    required property var modelData
                    width: reviewList.width
                    height: reviewContents.implicitHeight + 20
                    color: Theme.elevated
                    radius: Theme.radiusCard
                    ColumnLayout {
                        id: reviewContents
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: parent.top
                        anchors.margins: 10
                        spacing: 5
                        RowLayout {
                            Layout.fillWidth: true
                            Text { Layout.fillWidth: true; text: reviewRow.modelData.title || "未命名曲目"; color: Theme.text; font.pixelSize: 13; wrapMode: Text.Wrap }
                            Text { text: panel.costLabel(reviewRow.modelData); color: Theme.amber; font.pixelSize: 11 }
                            StatusPill { text: panel.phaseLabel(reviewRow.modelData.phase); tone: reviewRow.modelData.phase === "ready" ? "green" : "amber" }
                        }
                        Text { Layout.fillWidth: true; text: "上传源  " + (reviewRow.modelData.path || "未核验路径"); color: Theme.secondary; font.pixelSize: 11; wrapMode: Text.WrapAnywhere }
                        Text { Layout.fillWidth: true; text: "版本  " + (reviewRow.modelData.versionId || "未核验版本"); color: Theme.muted; font.family: Theme.numberFont; font.pixelSize: 9; wrapMode: Text.WrapAnywhere }
                        Text { visible: !!reviewRow.modelData.detail; Layout.fillWidth: true; text: reviewRow.modelData.detail || ""; color: Theme.amber; font.pixelSize: 11; wrapMode: Text.Wrap }
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true; spacing: 12
                Text {
                    Layout.fillWidth: true; wrapMode: Text.Wrap
                    text: "确认后仍需手动启动。暂停只会停止后续任务，已受理的云任务会保留。"
                    color: Theme.secondary; font.pixelSize: 12
                }
                ActionButton {
                    objectName: "offlineBatchReviewConfirm"
                    text: panel.reviewed ? "已确认本次计划" : "确认曲目和费用"
                    tone: "primary"; enabled: panel.canStart && !panel.reviewed
                    onClicked: { panel.reviewedBatch = panel.batch; reviewDialog.close(); }
                }
            }
        }
    }
    Dialog {
        id: versionsDialog
        objectName: "offlineLyricVersionsDialog"
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(760, parent ? parent.width - 48 : 760)
        height: Math.min(540, parent ? parent.height - 48 : 540)
        modal: true
        padding: 18
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Rectangle { radius: Theme.radiusCard; color: Theme.surface; border.color: Theme.strokeStrong }
        property string songVersion: ""
        property string songTitle: ""
        property var versions: []
        property var selected: null
        property var lines: []
        function showSong(track) {
            songVersion = track.versionId;
            songTitle = track.title;
            versions = controller.lyricVersions(songVersion);
            selectVersion(versions.find(function(version) { return version.pending; }) || versions[0] || null);
            open();
        }
        function selectVersion(version) {
            selected = version;
            lines = version ? controller.lyricVersionLines(songVersion, version.revisionId) : [];
            revisionLines.positionViewAtBeginning();
        }
        contentItem: ColumnLayout {
            spacing: 10
            RowLayout {
                Layout.fillWidth: true
                Text { Layout.fillWidth: true; text: "歌词版本 · " + versionsDialog.songTitle; color: Theme.text; font.pixelSize: 18; elide: Text.ElideRight }
                ActionButton { text: "关闭"; onClicked: versionsDialog.close() }
            }
            Text { Layout.fillWidth: true; text: "选一个版本查看歌词和时间码。确认后切换现场使用的歌词。"; color: Theme.secondary; font.pixelSize: 12; wrapMode: Text.Wrap }
            RowLayout {
                Layout.fillWidth: true; Layout.fillHeight: true
                spacing: 12
                ListView {
                    id: versionList
                    Layout.preferredWidth: 220; Layout.fillHeight: true
                    clip: true; spacing: 6
                    model: versionsDialog.versions
                    ScrollBar.vertical: ScrollBar {}
                    delegate: ActionButton {
                        required property var modelData
                        objectName: "offlineLyricRevision-" + modelData.revisionId
                        width: versionList.width
                        text: modelData.source + (modelData.active ? " · 当前使用" : modelData.pending ? " · 待审阅" : " · 已保留") +
                              (modelData.createdMs ? "\n" + Qt.formatDateTime(new Date(modelData.createdMs), "MM-dd HH:mm:ss") : "")
                        selected: versionsDialog.selected !== null && versionsDialog.selected.revisionId === modelData.revisionId
                        onClicked: versionsDialog.selectVersion(modelData)
                    }
                }
                ListView {
                    id: revisionLines
                    objectName: "offlineLyricRevisionPreview"
                    Layout.fillWidth: true; Layout.fillHeight: true
                    clip: true; spacing: 7
                    model: versionsDialog.lines
                    ScrollBar.vertical: ScrollBar {}
                    delegate: Text {
                        required property string modelData
                        width: revisionLines.width - 12
                        text: modelData; textFormat: Text.PlainText
                        color: Theme.secondary; font.pixelSize: 13; wrapMode: Text.WrapAnywhere
                    }
                }
            }
            ActionButton {
                objectName: "offlineUseLyricVersion"
                Layout.alignment: Qt.AlignRight
                text: "使用此版本"; tone: "primary"
                enabled: versionsDialog.selected !== null && !versionsDialog.selected.active && versionsDialog.lines.length > 0
                onClicked: {
                    controller.useLyricVersion(versionsDialog.songVersion, versionsDialog.selected.revisionId);
                    versionsDialog.close();
                }
            }
        }
    }
    Dialog {
        id: clearConfirm
        objectName: "setlistClearConfirm"
        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true; padding: 18; width: 340
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Rectangle { radius: Theme.radiusCard; color: Theme.elevated; border.color: Theme.strokeStrong }
        contentItem: ColumnLayout {
            spacing: 12
            Text { text: "清空今晚歌单？"; color: Theme.text; font.pixelSize: 16; font.weight: Font.Medium }
            Text { Layout.fillWidth: true; text: "只清歌单，曲库和歌词都不动。"; color: Theme.secondary; font.pixelSize: 12; wrapMode: Text.Wrap }
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                StudioButton { text: "取消"; onClicked: clearConfirm.close() }
                ActionButton { objectName: "setlistClearConfirmButton"; text: "清空"; tone: "danger"; onClicked: { controller.clearSetlist(false); clearConfirm.close(); } }
            }
        }
    }
}
