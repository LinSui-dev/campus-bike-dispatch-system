import SwiftUI

@main
struct CampusDispatchApp: App {
    @State private var store = DriverStore()

    var body: some Scene {
        WindowGroup {
            ContentView()
                .environment(store)
                .task { store.start() }
        }
    }
}
